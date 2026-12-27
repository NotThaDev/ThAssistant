#ifndef THA_COLORS_H
#define THA_COLORS_H

#include <cstdint>

// Palette of docs/assets/face-mockup.html and dashboard-mockup.html (object C). The only place with color values.
namespace ThaColors {
constexpr uint32_t kAmethyst = 0x7C3AED;  // screen behind the logo
constexpr uint32_t kLilac = 0xC4B5FD;     // listening rings, sleeping z
constexpr uint32_t kMist = 0xF5F0FF;      // face features, text
constexpr uint32_t kInk = 0x1E1038;       // display background
constexpr uint32_t kHalo = 0xF0AE00;      // golden halo
constexpr uint32_t kError = 0xFDA29B;     // error text, horns, warning triangle
constexpr uint32_t kOff = 0x8B8499;       // disconnected halo
constexpr uint32_t kTrack = 0x4A4060;    // empty part of the timer bar
}  // namespace ThaColors

#endif  // THA_COLORS_H
