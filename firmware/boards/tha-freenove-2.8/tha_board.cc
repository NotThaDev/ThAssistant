#include <esp_lcd_panel_vendor.h>
#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>

#include <wifi_station.h>
#include "wifi_board.h"
#include "codecs/es8311_audio_codec.h"
#include "display/lcd_display.h"
#include "tha_backlight.h"
#include "tha_dashboard.h"
#include "tha_display.h"
#include "application.h"
#include "button.h"
#include "config.h"
#include "mcp_server.h"
#include "adc_battery_monitor.h"
#include "settings.h"
#include "system_info.h"
#include "ota.h"
#include "device_state.h"
#include <wifi_manager.h>
#include <cJSON.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <expected>
#include <optional>
#include <string>
#include <vector>

#include <esp_log.h>
#include <esp_app_desc.h>
#include <esp_ota_ops.h>
#include <esp_partition.h>
#include <psa/crypto.h>
#include <driver/i2c_master.h>
#include <driver/spi_common.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <esp_timer.h>
#include <esp_system.h>
#include <esp_heap_caps.h>
#include <driver/temperature_sensor.h>
#include <driver/usb_serial_jtag.h>

#include "led/single_led.h"
#include "system_reset.h"
#include "esp_lcd_ili9341.h"

#define TAG "ThaBoard"

class TouchDriver {
public:
    TouchDriver() : dev_(nullptr) {}

    bool Init(i2c_master_bus_handle_t bus, uint8_t addr) {
        i2c_device_config_t cfg = {
            .device_address = addr,
            .scl_speed_hz = 400000,
            .scl_wait_us = 0,
        };
        return i2c_master_bus_add_device(bus, &cfg, &dev_) == ESP_OK;
    }

    bool Read(bool &touched, uint16_t &x, uint16_t &y) {
        touched = false;
        x = y = 0;
        if (!dev_) return false;

        uint8_t reg = 0x02;
        uint8_t buf[5];
        if (i2c_master_transmit_receive(dev_, &reg, 1, buf, 5, 50) != ESP_OK) return false;

        uint8_t points = buf[0] & 0x0F;
        if (points == 0) return true;

        touched = true;
        x = ((buf[1] & 0x0F) << 8) | buf[2];
        y = ((buf[3] & 0x0F) << 8) | buf[4];
        return true;
    }

private:
    i2c_master_dev_handle_t dev_;
};

class ThaBoard : public WifiBoard {
private:
    Button boot_button_;
    LcdDisplay *display_;
    i2c_master_bus_handle_t codec_i2c_bus_;
    TouchDriver touch_;
    AdcBatteryMonitor* adc_battery_monitor_;

    void InitializeBatteryMonitor() {
        adc_battery_monitor_ = new AdcBatteryMonitor(ADC_UNIT_1, ADC_CHANNEL_8, 200000, 200000, GPIO_NUM_NC);
    }

    // ws://host:port/xiaozhi/v1/ -> http://host:port ("" if not a ws/wss URL)
    static std::string HttpBaseFromWs(const std::string& ws_url) {
        auto scheme_end = ws_url.find("://");
        if (scheme_end == std::string::npos) return "";
        std::string scheme = ws_url.substr(0, scheme_end) == "wss" ? "https" : "http";
        size_t host_start = scheme_end + 3;
        size_t host_end = ws_url.find('/', host_start);
        std::string host = ws_url.substr(host_start, host_end == std::string::npos ? std::string::npos : host_end - host_start);
        return scheme + "://" + host;
    }

    static constexpr int64_t kConfirmTimeoutUs = 5 * 60 * 1000000LL;

    // Commands from the server's answer; a missing key means no command.
    struct ServerCommands {
        std::optional<int> volume;
        std::optional<int> brightness;
        bool wake = false;
        bool sleep = false;
        bool stop_ringing = false;
        std::string dashboard, dashboard_data;  // as in self.show_dashboard
        std::string update_app, update_version, update_assets;  // paths on the server; not in any()

        bool any() const {
            return volume || brightness || wake || sleep || stop_ringing || !dashboard.empty();
        }
    };

    // Die temperature in whole °C. The sensor is installed once; if that fails it is not retried.
    static bool ReadTemperature(int& celsius) {
        static temperature_sensor_handle_t sensor = nullptr;
        static const bool ready = [] {
            temperature_sensor_config_t cfg = TEMPERATURE_SENSOR_CONFIG_DEFAULT(-10, 80);
            return temperature_sensor_install(&cfg, &sensor) == ESP_OK && temperature_sensor_enable(sensor) == ESP_OK;
        }();
        float value = 0;
        if (!ready || temperature_sensor_get_celsius(sensor, &value) != ESP_OK) return false;
        celsius = static_cast<int>(std::lround(value));
        return true;
    }

    // SHA-256 of the assets in flash, the same as the file on the server only if they are complete.
    static std::string HashAssets() {
        const esp_partition_t* partition =
            esp_partition_find_first(ESP_PARTITION_TYPE_ANY, ESP_PARTITION_SUBTYPE_ANY, "assets");
        uint32_t header[3];  // files, checksum, length of the rest
        if (partition == nullptr || esp_partition_read(partition, 0, header, sizeof(header)) != ESP_OK ||
            header[2] > partition->size - sizeof(header)) {
            return "none";  // empty, or a download cut in the middle
        }
        const size_t total = sizeof(header) + header[2];
        std::vector<uint8_t> buffer(4096);
        psa_hash_operation_t hash = PSA_HASH_OPERATION_INIT;
        bool ok = psa_crypto_init() == PSA_SUCCESS && psa_hash_setup(&hash, PSA_ALG_SHA_256) == PSA_SUCCESS;
        for (size_t at = 0; ok && at < total; at += buffer.size()) {
            const size_t size = std::min(buffer.size(), total - at);
            ok = esp_partition_read(partition, at, buffer.data(), size) == ESP_OK &&
                 psa_hash_update(&hash, buffer.data(), size) == PSA_SUCCESS;
            if (at % (64 * 1024) == 0) vTaskDelay(1);  // the wake word engine needs the CPU too
        }
        uint8_t digest[32];
        size_t length = 0;
        if (!ok || psa_hash_finish(&hash, digest, sizeof(digest), &length) != PSA_SUCCESS) {
            psa_hash_abort(&hash);
            return "none";
        }
        std::string hex;
        char byte[3];
        for (uint8_t b : digest) {
            snprintf(byte, sizeof(byte), "%02x", b);
            hex += byte;
        }
        return hex;
    }

    // A new firmware is confirmed by the first answer of the server (Application::CheckNewVersion).
    static bool IsPendingVerify() {
        esp_ota_img_states_t state;
        return esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK &&
               state == ESP_OTA_IMG_PENDING_VERIFY;
    }

    // Runs in the server check task: the board sends no reports while it downloads, and the server relies on it.
    void Update(const std::string& base, const ServerCommands& commands) {
        auto &app = Application::GetInstance();
        static_cast<ThaDisplay*>(display_)->CloseDashboard();
        if (!commands.update_app.empty()) {
            // The published firmware has no address in it: keep the one in use.
            const std::string address = Ota().GetCheckVersionUrl();
            {
                Settings settings("wifi", true);
                if (settings.GetString("server_url") != address) settings.SetString("server_url", address);
            }
            if (!app.UpgradeFirmware(base + commands.update_app, commands.update_version)) {
                app.SetDeviceState(kDeviceStateIdle);
            }
            return;
        }
        {
            Settings settings("assets", true);
            settings.SetString("download_url", base + commands.update_assets);  // downloaded at the next start
        }
        app.Schedule([]() { Application::GetInstance().Reboot(); });
        vTaskDelay(pdMS_TO_TICKS(30000));  // no more reports before the restart
    }

    // The board's state for the server: what the server shows and what it needs to decide.
    static std::string BuildReport(ThaDisplay* display, const std::string& assets) {
        auto& board = Board::GetInstance();
        Settings settings("display");
        cJSON* root = cJSON_CreateObject();
        cJSON_AddNumberToObject(root, "volume", board.GetAudioCodec()->output_volume());
        cJSON_AddNumberToObject(root, "brightness", settings.GetInt("brightness", 100));
        int level = 0;
        bool charging = false, discharging = false;
        if (board.GetBatteryLevel(level, charging, discharging)) {
            cJSON_AddNumberToObject(root, "battery", level);
            cJSON_AddBoolToObject(root, "charging", charging);
        } else {
            cJSON_AddNullToObject(root, "battery");
            cJSON_AddNullToObject(root, "charging");
        }
        int rssi = WifiManager::GetInstance().GetRssi();
        cJSON_AddNumberToObject(root, "rssi", std::clamp(rssi, -127, 0));
        std::string firmware = esp_app_get_description()->version;
        if (firmware.size() > 32) firmware.resize(32);
        cJSON_AddStringToObject(root, "firmware", firmware.c_str());
        cJSON_AddStringToObject(root, "assets", assets.c_str());  // "" = not known yet
        const auto timer = display->GetTimerStatus();
        if (timer.active) {
            cJSON_AddNumberToObject(root, "timer", timer.left);
        } else {
            cJSON_AddNullToObject(root, "timer");
        }
        cJSON_AddBoolToObject(root, "ringing", timer.ringing);
        cJSON_AddBoolToObject(root, "pairing", true);  // the server can send the pairing code
        // Only a computer is seen: a wall charger or a power bank sends no USB signal.
        cJSON_AddBoolToObject(root, "usb", usb_serial_jtag_is_connected());
        cJSON_AddNumberToObject(root, "uptime", esp_timer_get_time() / 1000000);
        cJSON_AddStringToObject(root, "reset_reason", Board::ResetReasonName(esp_reset_reason()));
        // Internal RAM only: the total with the PSRAM hides a shortage.
        cJSON_AddNumberToObject(root, "heap_free", heap_caps_get_free_size(MALLOC_CAP_INTERNAL));
        cJSON_AddNumberToObject(root, "heap_min", heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL));
        cJSON_AddNumberToObject(root, "heap_total", heap_caps_get_total_size(MALLOC_CAP_INTERNAL));
        int celsius = 0;
        if (ReadTemperature(celsius)) {
            cJSON_AddNumberToObject(root, "temperature", celsius);
        } else {
            cJSON_AddNullToObject(root, "temperature");
        }
        // A name can hold bytes that are not valid text, and would break the JSON.
        std::string ssid = WifiManager::GetInstance().GetSsid();
        std::replace_if(ssid.begin(), ssid.end(), [](unsigned char c) { return c < 0x20 || c > 0x7E; }, '?');
        cJSON_AddStringToObject(root, "ssid", ssid.c_str());
        std::string ip = WifiManager::GetInstance().GetIpAddress();
        cJSON_AddStringToObject(root, "ip", ip.c_str());
        char* text = cJSON_PrintUnformatted(root);
        std::string body = text ? text : "{}";
        cJSON_free(text);
        cJSON_Delete(root);
        return body;
    }

    // One POST /xiaozhi/status with the report. Any failure (no answer, non-200, bad body) is kUnreachable.
    static ThaDisplay::ServerState CheckServer(const std::string& url, std::string token,
                                               ThaDisplay* display, const std::string& assets,
                                               ServerCommands& commands) {
        if (token.find(' ') == std::string::npos) token = "Bearer " + token;
        auto http = Board::GetInstance().GetNetwork()->CreateHttp(0);
        // The server holds the request up to 8 seconds before it answers.
        http->SetTimeout(15000);
        http->SetHeader("Authorization", token);
        http->SetHeader("Device-Id", SystemInfo::GetMacAddress());
        http->SetHeader("Content-Type", "application/json");
        http->SetContent(BuildReport(display, assets));
        if (!http->Open("POST", url)) return ThaDisplay::ServerState::kUnreachable;
        auto status = http->GetStatusCode();
        if (!status || *status != 200) {
            http->Close();
            return ThaDisplay::ServerState::kUnreachable;
        }
        std::string body = http->ReadAll();
        http->Close();

        ThaDisplay::ServerState result = ThaDisplay::ServerState::kUnreachable;
        cJSON* root = cJSON_Parse(body.c_str());
        cJSON* llm = root ? cJSON_GetObjectItem(root, "llm") : nullptr;
        if (cJSON_IsString(llm)) {
            if (strcmp(llm->valuestring, "ok") == 0) result = ThaDisplay::ServerState::kOk;
            else if (strcmp(llm->valuestring, "missing_key") == 0) result = ThaDisplay::ServerState::kMissingKey;
        }
        // Only a valid answer can carry commands.
        cJSON* cmds = result != ThaDisplay::ServerState::kUnreachable ? cJSON_GetObjectItem(root, "commands") : nullptr;
        if (cJSON_IsObject(cmds)) {
            cJSON* volume = cJSON_GetObjectItem(cmds, "volume");
            if (cJSON_IsNumber(volume)) commands.volume = std::clamp(static_cast<int>(std::lround(volume->valuedouble)), 0, 100);
            cJSON* brightness = cJSON_GetObjectItem(cmds, "brightness");
            if (cJSON_IsNumber(brightness)) commands.brightness = std::clamp(static_cast<int>(std::lround(brightness->valuedouble)), 10, 100);
            commands.wake = cJSON_IsTrue(cJSON_GetObjectItem(cmds, "wake"));
            commands.sleep = cJSON_IsTrue(cJSON_GetObjectItem(cmds, "sleep"));
            commands.stop_ringing = cJSON_IsTrue(cJSON_GetObjectItem(cmds, "stop_ringing"));
            cJSON* dashboard = cJSON_GetObjectItem(cmds, "dashboard");
            cJSON* name = cJSON_GetObjectItem(dashboard, "name");
            cJSON* data = cJSON_GetObjectItem(dashboard, "data");
            if (cJSON_IsString(name)) commands.dashboard = name->valuestring;
            if (cJSON_IsString(data)) commands.dashboard_data = data->valuestring;
            cJSON* update = cJSON_GetObjectItem(cmds, "update");
            cJSON* update_app = cJSON_GetObjectItem(update, "app");
            cJSON* update_version = cJSON_GetObjectItem(update, "version");
            cJSON* update_assets = cJSON_GetObjectItem(update, "assets");
            if (cJSON_IsString(update_app)) commands.update_app = update_app->valuestring;
            if (cJSON_IsString(update_version)) commands.update_version = update_version->valuestring;
            if (cJSON_IsString(update_assets)) commands.update_assets = update_assets->valuestring;
        }
        cJSON_Delete(root);
        return result;
    }

    static void ServerCheckTask(void *arg) {
        auto *self = static_cast<ThaBoard*>(arg);
        auto *display = static_cast<ThaDisplay*>(self->display_);
        auto &app = Application::GetInstance();
        bool was_reachable = false;
        int failures = 0;
        bool stack_logged = false;
        int delay_ms = 5000;
        bool pending_verify = IsPendingVerify();
        std::string assets;  // hashed once: they change only with a restart

        while (true) {
            vTaskDelay(pdMS_TO_TICKS(delay_ms));
            delay_ms = 5000;

            if (pending_verify && (pending_verify = IsPendingVerify())) {
                if (esp_timer_get_time() > kConfirmTimeoutUs) {
                    ESP_LOGE(TAG, "The new firmware got no answer from the server: going back to the previous one");
                    esp_ota_mark_app_invalid_rollback_and_reboot();
                }
                continue;  // no report from a firmware that is not confirmed
            }

            DeviceState state = app.GetDeviceState();
            if (state == kDeviceStateUpgrading) continue;  // downloading the assets at the start
            // First Wi-Fi setup: nothing to check yet.
            if (state == kDeviceStateStarting || state == kDeviceStateWifiConfiguring) continue;

            Settings settings("websocket", false);
            std::string ws_url = settings.GetString("url");
            std::string token = settings.GetString("token");
            // Not paired yet.
            if (ws_url.empty() || token.empty()) continue;

            const std::string base = HttpBaseFromWs(ws_url);
            if (base.empty()) continue;
            if (assets.empty() && state == kDeviceStateIdle) assets = HashAssets();

            ServerCommands commands;
            auto result = CheckServer(base + "/xiaozhi/status", token, display, assets, commands);
            // The request can last several seconds: read the state again.
            state = app.GetDeviceState();

            if (result == ThaDisplay::ServerState::kUnreachable) {
                // One lost request must not close a conversation or show the disconnected face.
                if (++failures < 2) continue;
                display->SetServerState(result);
                if (was_reachable || state != kDeviceStateIdle) {
                    app.CloseConversation();
                }
                was_reachable = false;
            } else {
                failures = 0;
                display->SetServerState(result);
                was_reachable = true;
                delay_ms = 500;  // the next report comes soon after a good answer
                if (!stack_logged) {
                    ESP_LOGI(TAG, "server_check stack free: %u bytes", (unsigned)uxTaskGetStackHighWaterMark(nullptr));
                    stack_logged = true;
                }
                if ((!commands.update_app.empty() || !commands.update_assets.empty()) && state == kDeviceStateIdle) {
                    self->Update(base, commands);
                    continue;
                }
                if (commands.any()) {
                    // Applied in the main task, in one step.
                    app.Schedule([self, commands]() {
                        if (commands.volume) self->GetAudioCodec()->SetOutputVolume(*commands.volume);
                        if (commands.brightness) {
                            self->GetBacklight()->SetBrightness(static_cast<uint8_t>(*commands.brightness), true);
                        }
                        if (commands.stop_ringing) self->StopRinging();
                        if (!commands.dashboard.empty()) {
                            // Only the server opens the pairing view, and only its "none" closes it.
                            if (commands.dashboard == "none") static_cast<ThaDisplay*>(self->display_)->ClosePairing();
                            const std::string error = commands.dashboard == "codice"
                                ? self->ShowPairing(commands.dashboard_data)
                                : self->ShowDashboard(commands.dashboard, commands.dashboard_data);
                            if (!error.empty()) ESP_LOGW(TAG, "%s", error.c_str());
                        }
                        if (commands.sleep) {
                            static_cast<ThaDisplay*>(self->display_)->CloseDashboard();
                            static_cast<ThaDisplay*>(self->display_)->Sleep();
                        }
                        auto &app = Application::GetInstance();
                        if (commands.wake && app.GetDeviceState() == kDeviceStateIdle) {
                            self->StopRinging();
                            app.ToggleChatState();
                        }
                    });
                }
            }
        }
    }

    void InitializeServerCheck() {
        xTaskCreatePinnedToCore(ServerCheckTask, "server_check", 8192, this, 3, nullptr, 0);
    }

    // Silences a ringing timer. Also drops the sound already queued, so it stops at once.
    bool StopRinging() {
        if (!static_cast<ThaDisplay*>(display_)->StopRinging()) return false;
        Application::GetInstance().GetAudioService().ResetDecoder();
        return true;
    }

    static void TouchTask(void *arg) {
        auto *self = static_cast<ThaBoard*>(arg);
        auto &app = Application::GetInstance();

        uint32_t last_tap = 0;
        uint32_t down_start = 0;
        bool down = false;

        while (true) {
            bool t;
            uint16_t x, y;
            self->touch_.Read(t, x, y);

            uint32_t now = esp_timer_get_time() / 1000;

            if (t) {
                if (!down) {
                    down = true;
                    down_start = now;
                }
            }

            if (!t && down) {
                down = false;

                if (self->StopRinging()) {
                    last_tap = 0;  // this touch only stops the ring
                } else {
                    uint32_t press = now - down_start;

                    // long tap
                    if (press > 3000) {
                        self->EnterWifiConfigMode();
                    } else {
                        // double tap
                        if (now - last_tap < 250) {
                            app.StartListening();
                            last_tap = 0;
                        } else {
                            // single tap
                            app.ToggleChatState();
                            last_tap = now;
                        }
                    }
                }
            }

            vTaskDelay(pdMS_TO_TICKS(50));
        }
    }

    void InitializeTouch() {
        if (!touch_.Init(codec_i2c_bus_, 0x38)) return;
        xTaskCreatePinnedToCore(TouchTask, "touch_task", 4096, this, 5, nullptr, 0);
    }

    void InitializeI2c() {
        i2c_master_bus_config_t i2c_bus_cfg = {
            .i2c_port = AUDIO_CODEC_I2C_NUM,
            .sda_io_num = AUDIO_CODEC_I2C_SDA_PIN,
            .scl_io_num = AUDIO_CODEC_I2C_SCL_PIN,
            .clk_source = I2C_CLK_SRC_DEFAULT,
            .glitch_ignore_cnt = 7,
            .intr_priority = 0,
            .trans_queue_depth = 0,
            .flags = {
                .enable_internal_pullup = 1,
            },
        };
        ESP_ERROR_CHECK(i2c_new_master_bus(&i2c_bus_cfg, &codec_i2c_bus_));
    }

    void InitializeSpi() {
        spi_bus_config_t buscfg = {};
        buscfg.mosi_io_num = DISPLAY_MOSI_PIN;
        buscfg.miso_io_num = DISPLAY_MIS0_PIN;
        buscfg.sclk_io_num = DISPLAY_SCK_PIN;
        buscfg.quadwp_io_num = GPIO_NUM_NC;
        buscfg.quadhd_io_num = GPIO_NUM_NC;
        buscfg.max_transfer_sz = DISPLAY_WIDTH * DISPLAY_HEIGHT * sizeof(uint16_t);
        ESP_ERROR_CHECK(spi_bus_initialize(LCD_SPI_HOST, &buscfg, SPI_DMA_CH_AUTO));
    }

    void InitializeButtons() {
        boot_button_.OnClick([this]() {
            if (StopRinging()) return;
            auto &app = Application::GetInstance();
            if (app.GetDeviceState() == kDeviceStateStarting) {
                EnterWifiConfigMode();
            }
            app.ToggleChatState();
        });
    }

    void InitializeLcdDisplay() {
        esp_lcd_panel_io_handle_t panel_io = nullptr;
        esp_lcd_panel_handle_t panel = nullptr;
        // 液晶屏控制IO初始化
        ESP_LOGD(TAG, "Install panel IO");
        esp_lcd_panel_io_spi_config_t io_config = {};
        io_config.cs_gpio_num = DISPLAY_CS_PIN;
        io_config.dc_gpio_num = DISPLAY_DC_PIN;
        io_config.spi_mode = DISPLAY_SPI_MODE;
        io_config.pclk_hz = DISPLAY_SPI_SCLK_HZ;
        io_config.trans_queue_depth = 10;
        io_config.lcd_cmd_bits = 8;
        io_config.lcd_param_bits = 8;
        ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(LCD_SPI_HOST, &io_config, &panel_io));

        // 初始化液晶屏驱动芯片
        ESP_LOGD(TAG, "Install LCD driver");
        esp_lcd_panel_dev_config_t panel_config = {};
        panel_config.reset_gpio_num = DISPLAY_RST_PIN;
        panel_config.rgb_ele_order = DISPLAY_RGB_ORDER;
        panel_config.bits_per_pixel = 16;
        ESP_ERROR_CHECK(esp_lcd_new_panel_ili9341(panel_io, &panel_config, &panel));
        ESP_LOGI(TAG, "Install LCD driver ILI9341");
        esp_lcd_panel_reset(panel);

        esp_lcd_panel_init(panel);
        esp_lcd_panel_invert_color(panel, DISPLAY_INVERT_COLOR);
        esp_lcd_panel_swap_xy(panel, DISPLAY_SWAP_XY);
        esp_lcd_panel_mirror(panel, DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y);
        display_ = new ThaDisplay(panel_io, panel,
            DISPLAY_WIDTH, DISPLAY_HEIGHT,
            DISPLAY_OFFSET_X, DISPLAY_OFFSET_Y,
            DISPLAY_MIRROR_X, DISPLAY_MIRROR_Y, DISPLAY_SWAP_XY);
    }

    // Weather and table JSON from the server. Strings are cut to 200 bytes, never inside a UTF-8 character.
    static bool ReadText(cJSON* item, std::string& out) {
        if (!cJSON_IsString(item) || item->valuestring == nullptr) return false;
        out = item->valuestring;
        if (out.size() > 200) {
            size_t cut = 200;
            while (cut > 0 && (static_cast<unsigned char>(out[cut]) & 0xC0) == 0x80) cut--;  // continuation byte
            out.resize(cut);
        }
        return true;
    }

    static bool ReadString(cJSON* root, const char* key, std::string& out) {
        return ReadText(cJSON_GetObjectItem(root, key), out);
    }

    // A count for the chart: finite, 0 to 1e9.
    static bool ReadCount(cJSON* item, int& out) {
        if (!cJSON_IsNumber(item)) return false;
        const double v = item->valuedouble;
        if (!std::isfinite(v) || v < 0 || v > 1e9) return false;
        out = static_cast<int>(std::lround(v));
        return true;
    }

    static bool ReadInt(cJSON* item, int& out) {
        if (!cJSON_IsNumber(item)) return false;
        const double v = item->valuedouble;
        if (!std::isfinite(v) || v < -999 || v > 999) return false;
        out = static_cast<int>(std::lround(v));
        return true;
    }

    // A missing key or null means no value.
    static bool ReadOptionalInt(cJSON* root, const char* key, bool& has, int& out) {
        cJSON* item = cJSON_GetObjectItem(root, key);
        has = item != nullptr && !cJSON_IsNull(item);
        return !has || ReadInt(item, out);
    }

    static bool ParseWeather(const std::string& data, ThaWeather& out) {
        cJSON* root = cJSON_Parse(data.c_str());
        const bool ok = cJSON_IsObject(root) &&
            ReadString(root, "city", out.city) && ReadString(root, "day", out.day) &&
            ReadString(root, "text", out.text) && ReadString(root, "icon", out.icon) &&
            ReadInt(cJSON_GetObjectItem(root, "max"), out.max) &&
            ReadInt(cJSON_GetObjectItem(root, "min"), out.min) &&
            ReadOptionalInt(root, "temp", out.has_temp, out.temp) &&
            ReadOptionalInt(root, "rain", out.has_rain, out.rain);
        cJSON_Delete(root);
        return ok;
    }

    // {"title", "columns": [0..2], "rows": [[label, value, value?] x1..3], "chart": {"label", "values": [1..7]}}
    // chart is optional.
    static bool ParseTableJson(cJSON* root, ThaTable& out) {
        if (!cJSON_IsObject(root) || !ReadString(root, "title", out.title)) return false;
        cJSON* columns = cJSON_GetObjectItem(root, "columns");
        if (!cJSON_IsArray(columns) || cJSON_GetArraySize(columns) > 2) return false;
        for (cJSON* item = columns->child; item; item = item->next) {
            std::string column;
            if (!ReadText(item, column)) return false;
            out.columns.push_back(column);
        }
        cJSON* rows = cJSON_GetObjectItem(root, "rows");
        if (!cJSON_IsArray(rows) || cJSON_GetArraySize(rows) < 1 || cJSON_GetArraySize(rows) > 3) return false;
        for (cJSON* row = rows->child; row; row = row->next) {
            if (!cJSON_IsArray(row) || cJSON_GetArraySize(row) < 2 || cJSON_GetArraySize(row) > 3) return false;
            std::vector<std::string> cells;
            for (cJSON* item = row->child; item; item = item->next) {
                std::string cell;
                if (!ReadText(item, cell)) return false;
                cells.push_back(cell);
            }
            out.rows.push_back(cells);
        }
        cJSON* chart = cJSON_GetObjectItem(root, "chart");
        if (chart == nullptr || cJSON_IsNull(chart)) return true;
        cJSON* values = cJSON_GetObjectItem(chart, "values");
        if (!cJSON_IsObject(chart) || !ReadString(chart, "label", out.chart_label) || !cJSON_IsArray(values) ||
            cJSON_GetArraySize(values) < 1 || cJSON_GetArraySize(values) > 7) {
            return false;
        }
        for (cJSON* item = values->child; item; item = item->next) {
            int count;
            if (!ReadCount(item, count)) return false;
            out.chart.push_back(count);
        }
        return true;
    }

    static bool ParseTable(const std::string& data, ThaTable& out) {
        cJSON* root = cJSON_Parse(data.c_str());
        const bool ok = ParseTableJson(root, out);
        cJSON_Delete(root);
        return ok;
    }

    // {"title", "gauges": [3 x {"label", "text", "percent": 0..100, "level"?: "good"|"low"|"critical"}]}
    static bool ParseGaugesJson(cJSON* root, ThaGauges& out) {
        if (!cJSON_IsObject(root) || !ReadString(root, "title", out.title)) return false;
        cJSON* gauges = cJSON_GetObjectItem(root, "gauges");
        if (!cJSON_IsArray(gauges) || cJSON_GetArraySize(gauges) != 3) return false;
        int i = 0;
        for (cJSON* item = gauges->child; item; item = item->next, i++) {
            ThaGauge& gauge = out.items[i];
            if (!cJSON_IsObject(item) || !ReadString(item, "label", gauge.label) || !ReadString(item, "text", gauge.text) ||
                !ReadCount(cJSON_GetObjectItem(item, "percent"), gauge.percent) || gauge.percent > 100) {
                return false;
            }
            if (cJSON_GetObjectItem(item, "level") != nullptr &&
                (!ReadString(item, "level", gauge.level) ||
                 (gauge.level != "good" && gauge.level != "low" && gauge.level != "critical"))) {
                return false;
            }
        }
        return true;
    }

    static bool ParseGauges(const std::string& data, ThaGauges& out) {
        cJSON* root = cJSON_Parse(data.c_str());
        const bool ok = ParseGaugesJson(root, out);
        cJSON_Delete(root);
        return ok;
    }

    // {"title", "code", "hint", "seconds": 1..600} or {"title", "hint", "done": true, "seconds"}: no code when done.
    static bool ParsePairing(const std::string& data, ThaPairing& out) {
        cJSON* root = cJSON_Parse(data.c_str());
        int seconds = 0;
        out.done = cJSON_IsObject(root) && cJSON_IsTrue(cJSON_GetObjectItem(root, "done"));
        const bool ok = cJSON_IsObject(root) && ReadString(root, "title", out.title) &&
            ReadString(root, "hint", out.hint) && (out.done || ReadString(root, "code", out.code)) &&
            ReadInt(cJSON_GetObjectItem(root, "seconds"), seconds) && seconds >= 1 && seconds <= 600;
        out.seconds = seconds;
        cJSON_Delete(root);
        return ok;
    }

    // From the server's command only, never from the tool: the language model does not know this name.
    std::string ShowPairing(const std::string& data) {
        ThaPairing pairing;
        if (!ParsePairing(data, pairing)) return "Missing or invalid pairing data.";
        static_cast<ThaDisplay*>(display_)->ShowPairing(pairing);
        return "";
    }

    // For the tool and for the web page's command. Returns the error, empty if it worked.
    std::string ShowDashboard(const std::string& name, const std::string& data, int seconds = 0) {
        auto* display = static_cast<ThaDisplay*>(display_);
        if (name == "none") {
            display->CloseDashboard();
        } else if (name == "orologio") {
            display->ShowClock(seconds);
        } else if (name == "timer") {
            if (!display->ShowTimer()) return "No timer is running.";
        } else if (name == "meteo") {
            ThaWeather weather;
            if (!ParseWeather(data, weather)) return "Missing or invalid weather data.";
            display->ShowWeather(weather, seconds);
        } else if (name == "consumi") {
            ThaTable table;
            if (!ParseTable(data, table)) return "Missing or invalid table data.";
            display->ShowTable(table, seconds);
        } else if (name == "stato") {
            ThaGauges gauges;
            if (!ParseGauges(data, gauges)) return "Missing or invalid gauge data.";
            display->ShowGauges(gauges, seconds);
        } else {
            return "Unknown dashboard '" + name + "'. Use one of: meteo, orologio, timer, consumi, stato, none.";
        }
        return "";
    }

    void InitializeTools() {
        McpServer::GetInstance().AddTool(
            "self.show_face",
            "Show Tha's face on the screen. Use it when the user asks you to show an emotion, or when a reply clearly calls for one.",
            PropertyList({Property("emotion", kPropertyTypeString)}),
            [this](const PropertyList& properties) -> ToolResult {
                std::string emotion = properties["emotion"].value<std::string>();
                if (emotion != "neutral" && emotion != "happy" && emotion != "sad" &&
                    emotion != "surprised" && emotion != "angry") {
                    return std::unexpected(std::string("Unknown emotion '") + emotion +
                        "'. Use one of: neutral, happy, sad, surprised, angry.");
                }
                static_cast<ThaDisplay*>(display_)->SetExpression(emotion);
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.go_to_sleep",
            "Put Tha to sleep. Call it when the user says goodnight or asks you to go to sleep, stop listening or turn off, in any language.",
            PropertyList(),
            [this](const PropertyList& properties) -> ToolResult {
                static_cast<ThaDisplay*>(display_)->Sleep();
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.show_dashboard",
            "Show a dashboard on the screen: 'meteo' (weather), 'orologio' (clock), 'timer' (the running timer), 'consumi' (AI usage table), 'stato' (board status: brightness, battery, power) or 'none' to close it and show only Tha's face.",
            PropertyList({Property("name", kPropertyTypeString), Property("data", kPropertyTypeString, std::string("")),
                Property("seconds", kPropertyTypeInteger, 0, 0, 3600)}),
            [this](const PropertyList& properties) -> ToolResult {
                const std::string error = ShowDashboard(properties["name"].value<std::string>(),
                    properties["data"].value<std::string>(), properties["seconds"].value<int>());
                if (!error.empty()) return std::unexpected(error);
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.set_timer",
            "Start a countdown timer that rings when it ends. Only one timer can run at a time.",
            PropertyList({Property("seconds", kPropertyTypeInteger, 1, 86400)}),
            [this](const PropertyList& properties) -> ToolResult {
                const int left = static_cast<ThaDisplay*>(display_)->SetTimer(properties["seconds"].value<int>());
                if (left > 0) {
                    return std::unexpected(std::string("A timer is already running: ") + std::to_string(left) +
                        " seconds left.");
                }
                return true;
            });
        McpServer::GetInstance().AddTool(
            "self.cancel_timer",
            "Cancel the running timer.",
            PropertyList(),
            [this](const PropertyList& properties) -> ToolResult {
                if (!static_cast<ThaDisplay*>(display_)->CancelTimer()) {
                    return std::unexpected(std::string("No timer is running."));
                }
                return true;
            });
    }

public:
    ThaBoard(): boot_button_(BOOT_BUTTON_GPIO)
    {
        InitializeI2c();
        InitializeBatteryMonitor();
        InitializeSpi();
        InitializeLcdDisplay();
        InitializeTouch();
        InitializeButtons();
        InitializeTools();
        InitializeServerCheck();
        Settings display_settings("display");
        GetBacklight()->SetBrightness(std::clamp<int>(display_settings.GetInt("brightness", 100), 10, 100));
    }

    virtual Led *GetLed() override {
        static SingleLed led(BUILTIN_LED_GPIO);
        return &led;
    }

    virtual AudioCodec* GetAudioCodec() override {
        static Es8311AudioCodec audio_codec(codec_i2c_bus_, AUDIO_CODEC_I2C_NUM,
            AUDIO_INPUT_SAMPLE_RATE, AUDIO_OUTPUT_SAMPLE_RATE, AUDIO_I2S_GPIO_MCLK, AUDIO_I2S_GPIO_BCLK,
            AUDIO_I2S_GPIO_WS, AUDIO_I2S_GPIO_DOUT, AUDIO_I2S_GPIO_DIN, AUDIO_CODEC_PA_PIN,
            AUDIO_CODEC_ES8311_ADDR, true, true);
        return &audio_codec;
    }

    virtual Display *GetDisplay() override { return display_; }

    virtual Backlight *GetBacklight() override {
        static ThaBacklight backlight(DISPLAY_BACKLIGHT_PIN, DISPLAY_BACKLIGHT_OUTPUT_INVERT);
        return &backlight;
    }

    virtual bool GetBatteryLevel(int &level, bool& charging, bool& discharging) override {
        charging = adc_battery_monitor_->IsCharging();
        discharging = adc_battery_monitor_->IsDischarging();
        level = adc_battery_monitor_->GetBatteryLevel();
        return true;
    }
};

DECLARE_BOARD(ThaBoard);
