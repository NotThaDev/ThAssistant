using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;

namespace MyHome.WebAPI.Models
{
    public class MagicHomeDevice
    {
        const int MAGIC_HOME_PORT = 5577;
        const int DISCOVERY_TIMEOUT_MS = 500;
        const int MAX_CONCURRENT_TASKS = 64;
        const int MAX_HOSTS = 254;
        const Int32 ON_STATE = 0x23;
        static readonly byte[] NewProtocolStateQuery = [0x81, 0x8A, 0x8B, 0x96];
        static readonly byte[] OriginalProtocolStateQuery = [0xEF, 0x01, 0x77];

        public string IpAddress { get; set; } = string.Empty;
        public string DeviceType { get; set; } = string.Empty;
        public bool IsOn { get; set; }
        public byte Red { get; set; }
        public byte Green { get; set; }
        public byte Blue { get; set; }

        /*
        * Magic Home Devices, tipically expose a TCP server on port 5577. 
        * This method scans the local subnet for devices with that port open, and returns their 
        * IP addresses.
        */
        public static async Task<List<MagicHomeDevice>> DiscoverAsync()
        {
            var localIp = GetLocalIpAddress();
            var subnetPrefix = ToSubnetPrefix(localIp);

            var found = new List<MagicHomeDevice>();
            var semaphore = new SemaphoreSlim(MAX_CONCURRENT_TASKS);
            var tasks = new List<Task>();

            var counter = 0;

            for (var host = 1; host <= MAX_HOSTS; host++)
            {
                var currentHost = host; // capture loop variable
                var ip = $"{subnetPrefix}.{currentHost}";

                tasks.Add(Task.Run(async () =>
                {
                    await semaphore.WaitAsync();
                    counter++;
                    Console.WriteLine($"{currentHost} enter semaphore (counter={counter})");
                    try
                    {
                        if (!await CheckMagicHomePortAsync(ip))
                        {
                            return;
                        }

                        var status = await QueryStatusAsync(ip);
                        lock (found)
                        {
                            found.Add(status ?? new MagicHomeDevice
                            {
                                IpAddress = ip,
                                DeviceType = "Unknown"

                            });
                        }
                    }
                    finally
                    {
                        semaphore.Release();
                        Console.WriteLine($"{currentHost} exit semaphore (counter={counter})");
                    }
                }));
            }

            await Task.WhenAll(tasks);

            return found.OrderBy(d => d.IpAddress).ToList();
        }

        private static async Task<bool> CheckMagicHomePortAsync(string ip)
        {
            try
            {
                using var client = new TcpClient();
                var connectTask = client.ConnectAsync(ip, MAGIC_HOME_PORT);
                if (await Task.WhenAny(connectTask, Task.Delay(DISCOVERY_TIMEOUT_MS)) != connectTask)
                {
                    return false;
                }

                await connectTask;
                return true;
            }
            catch
            {
                return false;
            }
        }

        /*
         * Connects to the device and sends a status query packet [0x81, 0x8A, 0x8B, checksum].
         * The device responds with 14 bytes:
         *   [0]  = 0x81 (header)
         *   [1]  = device type code
         *   [2]  = power state (0x23 = on, 0x24 = off)
         *   [5]  = R
         *   [6]  = G
         *   [7]  = B
         * Returns null if the device is unreachable or does not respond.
         */
        private static async Task<MagicHomeDevice?> QueryStatusAsync(string ip)
        {
            var newProtocolDevice = await QueryNewProtocolStatusAsync(ip);
            if (newProtocolDevice is not null)
            {
                return newProtocolDevice;
            }

            return await QueryOriginalProtocolStatusAsync(ip);
        }

        private static async Task<MagicHomeDevice?> QueryNewProtocolStatusAsync(string ip)
        {
            try
            {
                using var client = new TcpClient();
                var connectTask = client.ConnectAsync(ip, MAGIC_HOME_PORT);
                if (await Task.WhenAny(connectTask, Task.Delay(DISCOVERY_TIMEOUT_MS)) != connectTask)
                {
                    return null; // timeout
                }

                await connectTask; // throws if connection refused

                using var stream = client.GetStream();

                await WriteWithTimeoutAsync(stream, NewProtocolStateQuery, DISCOVERY_TIMEOUT_MS);

                var response = await ReadExactOrPartialAsync(stream, 14, DISCOVERY_TIMEOUT_MS);

                if (response.Length != 14 || response[0] != 0x81 || !HasValidChecksum(response))
                {
                    return null;
                }

                return new MagicHomeDevice
                {
                    IpAddress = ip,
                    DeviceType = ResolveDeviceType(response[1]),
                    IsOn = response[2] == ON_STATE,
                    Red = response[5],
                    Green = response[6],
                    Blue = response[7]
                };
            }
            catch
            {
                return null;
            }
        }

        private static async Task<MagicHomeDevice?> QueryOriginalProtocolStatusAsync(string ip)
        {
            try
            {
                using var client = new TcpClient();
                var connectTask = client.ConnectAsync(ip, MAGIC_HOME_PORT);
                if (await Task.WhenAny(connectTask, Task.Delay(DISCOVERY_TIMEOUT_MS)) != connectTask)
                {
                    return null;
                }

                await connectTask;

                using var stream = client.GetStream();

                await WriteWithTimeoutAsync(stream, OriginalProtocolStateQuery, DISCOVERY_TIMEOUT_MS);

                var response = await ReadExactOrPartialAsync(stream, 11, DISCOVERY_TIMEOUT_MS);

                if (response.Length != 11 || response[0] != 0x66 || response[1] != 0x01)
                {
                    return null;
                }

                return new MagicHomeDevice
                {
                    IpAddress = ip,
                    DeviceType = "Original LEDENET / MagicHome",
                    IsOn = response[2] == ON_STATE,
                    Red = response[6],
                    Green = response[7],
                    Blue = response[8]
                };
            }
            catch
            {
                return null;
            }
        }

        private static async Task WriteWithTimeoutAsync(NetworkStream stream, byte[] buffer, int timeoutMs)
        {
            using var cts = new CancellationTokenSource(timeoutMs);
            await stream.WriteAsync(buffer, cts.Token);
        }

        private static async Task<int> ReadWithTimeoutAsync(NetworkStream stream, Memory<byte> buffer, int timeoutMs)
        {
            using var cts = new CancellationTokenSource(timeoutMs);
            return await stream.ReadAsync(buffer, cts.Token);
        }

        private static async Task<byte[]> ReadExactOrPartialAsync(NetworkStream stream, int expectedLength, int timeoutMs)
        {
            var response = new byte[expectedLength];
            var totalRead = 0;

            while (totalRead < expectedLength)
            {
                var read = await ReadWithTimeoutAsync(stream, response.AsMemory(totalRead), timeoutMs);
                if (read == 0)
                {
                    break;
                }

                totalRead += read;
            }

            return response[..totalRead];
        }

        private static bool HasValidChecksum(byte[] response)
        {
            var expectedChecksum = response[..^1].Sum(b => b) & 0xFF;
            return expectedChecksum == response[^1];
        }

        // Maps the device type byte to a readable string.
        // Values documented by the MagicHome protocol.

        // #TODO make this a proper enum and add some constants for the statuses
        private static string ResolveDeviceType(byte typeCode) => typeCode switch
        {
            0x25 => "RGB Strip",
            0x35 => "RGBW Strip",
            0x44 => "Dimmable White Bulb",
            0x45 => "RGB Bulb",
            0x97 => "Socket / Plug",
            _ => $"Unknown (0x{typeCode:X2})"
        };

        private static string GetLocalIpAddress()
        {
            foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (nic.OperationalStatus != OperationalStatus.Up ||
                    nic.NetworkInterfaceType == NetworkInterfaceType.Loopback)
                {
                    continue;
                }

                foreach (var addr in nic.GetIPProperties().UnicastAddresses)
                {
                    if (addr.Address.AddressFamily == AddressFamily.InterNetwork)
                    {
                        return addr.Address.ToString();
                    }
                }
            }

            throw new InvalidOperationException("No active IPv4 interface found.");
        }

        private static string ToSubnetPrefix(string ip)
        {
            var parts = ip.Split('.');
            return $"{parts[0]}.{parts[1]}.{parts[2]}";
        }
    }
}