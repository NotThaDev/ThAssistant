using Microsoft.AspNetCore.Mvc;
using MyHome.WebAPI.Models;

namespace MyHome.WebAPI.Controllers
{
    [ApiController]
    [Route("home/device")]
    public class DeviceController : ControllerBase
    {
        // #TODO currently the discover only handle the MagicHome type devices
        [HttpGet("discover")]
        public async Task<ActionResult<List<MagicHomeDevice>>> Discover()
        {
            var devices = await MagicHomeDevice.DiscoverAsync();
            return Ok(devices);
        }
    }
}