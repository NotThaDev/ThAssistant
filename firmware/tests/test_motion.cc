// Checks that every transition of ThaMotion starts and ends exactly where the still screen is. No framework.
// Build and run: g++ -std=c++17 -Wall -Wextra -Werror firmware/tests/test_motion.cc -o /tmp/test_motion && /tmp/test_motion

#include <cstdio>

#include "../boards/tha-freenove-2.8/tha_motion.h"

// assert() is disabled by NDEBUG, so the checks are explicit and always run.
#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            std::printf("%s:%d: CHECK failed: %s (style %d)\n", __FILE__, __LINE__, #cond, s); \
            return 1;                                                        \
        }                                                                    \
    } while (0)

static bool Near(float a, float b) { return std::fabs(a - b) < 0.5f; }

int main() {
    using namespace ThaMotion;
    const Spot spots[] = {{160, 195, 0.85f, 0, 205, 0.42f}, {50, 92, 0.4f, -112, 0, 0.42f}, {160, 105.5f, 0.5f, 0, -135, 0.33f}};
    for (int s = 0; s < kStyles; s++) {
        const Style style = static_cast<Style>(s);
        const float end = kLengthMs[s];
        for (const Spot& a : spots) {
            for (const Spot& b : spots) {
                const Frame first = At(style, a, b, 0), last = At(style, a, b, end);
                CHECK(Near(first.x, a.x) && Near(first.y, a.y) && Near(first.k, a.k));
                CHECK(Near(last.x, b.x) && Near(last.y, b.y) && Near(last.k, b.k));
                CHECK(std::fabs(last.sx - 1) < 0.01f && std::fabs(last.sy - 1) < 0.01f);
                CHECK(Near(last.halo_x, 0) && Near(last.halo_y, 0) && !first.hoop && !last.hoop);
                for (float u = 0; u <= end; u += 10) {
                    const Frame f = At(style, a, b, u);
                    CHECK(std::isfinite(f.x + f.y + f.halo_x + f.halo_y + f.ring_x + f.ring_y + f.ring_ry));
                    CHECK(f.k > 0.3f && f.sx > 0.5f && f.sy > 0.5f);  // never flat or upside down
                }
            }
        }
        for (int i = 0; i < 8; i++) {  // the weather has the most pieces
            for (float y : {38.0f, 113.0f, 210.0f}) {
                CHECK(Near(Leaving(style, i, y, 0).x, 0) && Near(Leaving(style, i, y, 0).y, 0));
                CHECK(Leaving(style, i, y, end).y == kAway.y);
                CHECK(Arriving(style, i, y, 0).y == kAway.y);
                CHECK(Near(Arriving(style, i, y, end).x, 0) && Near(Arriving(style, i, y, end).y, 0));
            }
        }
    }
    std::printf("motion: ok\n");
    return 0;
}
