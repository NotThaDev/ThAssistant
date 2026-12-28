#ifndef THA_MOTION_H
#define THA_MOTION_H

#include <algorithm>
#include <cmath>
#include <cstdint>

// How Tha and the pieces of a view move when the view changes: docs/assets/transition-mockup.html.
// Only math, without LVGL or ESP-IDF, so firmware/tests/test_motion.cc runs it on a computer.
// u is the time from the start of the change, in ms.
namespace ThaMotion {

enum Style { kHop, kHoop, kPeekaboo, kStyles };
constexpr uint32_t kLengthMs[kStyles] = {1500, 1700, 1700};

// Where Tha stands (its feet, on the screen) and its size, then how to hide behind the nearest edge:
// the distance, and the part of it that leaves only the eyes in sight.
struct Spot {
    float x, y, k;
    float hide_x, hide_y, peek;
};

enum class Eyes { kOpen, kWide, kHappy };
enum class Mouth { kSmile, kOpen, kGrin };

struct Frame {
    float x = 0, y = 0, k = 1;                     // feet and size
    float sx = 1, sy = 1;                          // stretch
    float look_x = 0, look_y = 0;                  // offset of the eyes, in face units
    Eyes eyes = Eyes::kOpen;
    Mouth mouth = Mouth::kSmile;
    float halo_x = 0, halo_y = 0, halo_tilt = 0;   // away from its place, in face units
    bool hoop = false;                             // the halo is off the head: ring_* is on the screen
    float ring_x = 0, ring_y = 0, ring_rx = 0, ring_ry = 0, ring_w = 0, ring_tilt = 0;
};

// How far a piece of a view is from its place.
struct Offset {
    float x, y;
};
constexpr Offset kAway = {0, 400};  // out of the screen

inline float Seg(float u, float a, float b) { return std::clamp((u - a) / (b - a), 0.0f, 1.0f); }
inline float Mix(float a, float b, float k) { return a + (b - a) * k; }
inline float Ease(float k) { return k * k * (3 - 2 * k); }
inline float Hump(float k) { return sinf(3.14159265f * k); }
// Goes a little too far, then settles.
inline float Back(float k) {
    const float j = k - 1;
    return 1 + 2.7f * j * j * j + 1.7f * j * j;
}
inline float Wobble(float k) { return expf(-4 * k) * sinf(11 * k) * (1 - k); }

// When the hoop reaches this height.
inline float HoopAt(float y) { return 340 + 540 * (y - 10) / 224; }

inline Frame Hop(const Spot& a, const Spot& b, float u) {
    Frame f;
    const float fly = Seg(u, 180, 580), e = Ease(fly);
    const float dir = b.x > a.x ? 1 : b.x < a.x ? -1 : 0;
    const float crouch = Ease(Seg(u, 0, 160)) * (1 - Seg(u, 180, 250));
    f.k = Mix(a.k, b.k, e);
    f.x = Mix(a.x, b.x, e);
    f.y = Mix(a.y, b.y, e) - Hump(fly) * 40 * f.k;
    f.sy = 1 - 0.24f * crouch + 0.14f * Hump(fly) - 0.42f * Wobble(Seg(u, 580, 1150));
    f.sx = 1 + (1 - f.sy) * 0.7f;
    if (u < 640) {
        f.look_x = dir * 12 * Seg(u, 0, 100);
        f.look_y = (dir != 0 ? -4 : -10) * Seg(u, 0, 100);
    }
    if (u > 160 && u < 580) {
        f.eyes = Eyes::kWide;
        f.mouth = Mouth::kOpen;
    } else if (u > 640 && u < 1350) {
        f.eyes = Eyes::kHappy;
        f.mouth = Mouth::kGrin;
    }
    f.halo_x = -dir * 26 * Hump(fly);  // the halo falls back on last
    f.halo_y = -52 * Hump(Seg(u, 250, 820)) - 12 * Hump(Seg(u, 820, 980));
    f.halo_tilt = -dir * 14 * Hump(fly) + 30 * Wobble(Seg(u, 820, 1500));
    return f;
}

inline Frame Hoop(const Spot& a, const Spot& b, float u) {
    Frame f;
    const float e = Ease(Seg(u, 260, 760)), nod = Wobble(Seg(u, 1230, 1700));
    f.k = Mix(a.k, b.k, e);
    f.x = Mix(a.x, b.x, e);
    f.y = Mix(a.y, b.y, e);
    f.sy = 1 - 0.2f * Hump(Seg(u, 0, 240)) * (1 - Seg(u, 160, 240)) - 0.3f * nod;
    f.sx = 1 + (1 - f.sy) * 0.6f;

    const float home = Ease(Seg(u, 880, 1230));
    const float size = Ease(Seg(u, 100, 340)) * (1 - home);  // 0 on the head, 1 as wide as the screen
    f.hoop = u > 100 && u < 1700;
    f.ring_x = Mix(f.x, 160, size);
    f.ring_y = Mix(f.y - 167 * f.k * f.sy, Mix(10, 234, Seg(u, 340, 880)), size) - Hump(home) * 22;
    f.ring_rx = Mix(54 * f.k, 148, size);
    f.ring_ry = Mix(15 * f.k, 20, size) * cosf(home * 3.14159265f * 4);  // spins on the way back
    f.ring_w = Mix(11 * f.k, 9, size);
    f.ring_tilt = sinf(u / 90) * 5 * size + 30 * nod;

    const float watch = Seg(u, 100, 250) * (1 - Seg(u, 1150, 1230));
    f.look_x = std::clamp((f.ring_x - f.x) / 5, -14.0f, 14.0f) * watch;
    f.look_y = std::clamp((f.ring_y - f.y + 60 * f.k) / 6, -14.0f, 16.0f) * watch;
    if (u >= 1230) {
        f.eyes = Eyes::kHappy;
        f.mouth = Mouth::kGrin;
    } else if (u > 100) {
        f.mouth = Mouth::kOpen;
    }
    return f;
}

inline Frame Peekaboo(const Spot& a, const Spot& b, float u) {
    Frame f;
    const bool leaving = u < 560;
    const Spot& s = leaving ? a : b;
    // How hidden Tha is: 0 in its place, 1 behind the edge.
    auto hidden = [&s](float v) {
        if (v < 560) return Seg(v, 90, 360) * Seg(v, 90, 360) - 0.06f * Hump(Seg(v, 0, 120));
        if (v < 1050) return Mix(1, s.peek, Ease(Seg(v, 600, 780)));
        return s.peek * (1 - Back(Seg(v, 1050, 1330)));
    };
    // The halo lags, except when Tha moves up: there it would cross the face.
    const float lag = leaving ? (s.hide_y < 0 ? 0 : 150) : (s.hide_y > 0 ? 0 : 110);
    const float g = hidden(u), late = hidden(std::max(leaving ? 0.0f : 560.0f, u - lag));
    const float pop = Wobble(Seg(u, 1200, 1700));
    f.k = s.k;
    f.x = s.x + s.hide_x * g;
    f.y = s.y + s.hide_y * g;
    f.sy = 1 - 0.22f * pop;
    f.sx = 1 + 0.16f * pop;
    if (leaving) {
        f.look_x = s.hide_x < 0 ? -12 : 0;
        f.look_y = s.hide_y < 0 ? -12 : s.hide_y > 0 ? 12 : 0;
    } else if (u > 780 && u < 1050) {
        f.look_x = 12 * Hump((u - 780) / 135);  // left and right, to check the view
    }
    if (u > 1230) {
        f.eyes = Eyes::kHappy;
    } else if (u > 600) {
        f.eyes = Eyes::kWide;
    }
    if (u > 1100) f.mouth = Mouth::kGrin;
    f.halo_x = s.hide_x * (late - g) / s.k;
    f.halo_y = s.hide_y * (late - g) / s.k;
    f.halo_tilt = 40 * Wobble(Seg(u, 1300, 1700));
    return f;
}

inline Frame At(Style style, const Spot& a, const Spot& b, float u) {
    return style == kHop ? Hop(a, b, u) : style == kHoop ? Hoop(a, b, u) : Peekaboo(a, b, u);
}

// Piece number i, at height y, of the view that goes away.
inline Offset Leaving(Style style, int i, float y, float u) {
    if (style == kHoop) return u < HoopAt(y) ? Offset{0, 0} : kAway;
    const float k = style == kHop ? Seg(u, 60 + i * 18, 340 + i * 18) : Seg(u, 40 + i * 20, 340 + i * 20);
    if (k >= 1) return kAway;
    return style == kHop ? Offset{0, 260 * k * k} : Offset{340 * k * k, 0};
}

// The same for the view that comes.
inline Offset Arriving(Style style, int i, float y, float u) {
    const float start = style == kHoop ? HoopAt(y) : (style == kHop ? 580 : 480) + i * 45;
    if (u < start) return kAway;
    const float left = 1 - Back(Seg(u, start, start + (style == kHop ? 350 : style == kHoop ? 260 : 360)));
    if (style == kHop) return {0, left * (270 - y)};
    if (style == kHoop) return {0, left * -14};
    return {left * 320, 0};
}

}  // namespace ThaMotion

#endif  // THA_MOTION_H
