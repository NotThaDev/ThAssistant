// Runs the rules of ThaWakeGain on a computer. No framework.
// Build and run: g++ -std=c++17 -Wall -Wextra -Werror firmware/tests/test_wake_gain.cc -o /tmp/test_wake_gain && /tmp/test_wake_gain

#include <cstdio>
#include <vector>

#include "../boards/tha-freenove-2.8/tha_wake_gain.h"

// assert() is disabled by NDEBUG, so the checks are explicit and always run.
#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            std::printf("%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
            return 1;                                                        \
        }                                                                    \
    } while (0)

int main() {
    ThaWakeGain gain;
    auto next = [&gain](int peak) {
        std::vector<int16_t> samples(512, 0);
        samples[100] = static_cast<int16_t>(peak);
        return gain.Next(samples.data(), samples.size());
    };

    // Silence and a voice at 1 or 2 metres get the whole gain.
    CHECK(next(0) == 30);
    CHECK(next(330) == 30);

    // A loud sound is never clipped, from its first samples, also at the lowest value.
    for (int peak : {1093, 5000, 32767, -32768}) {
        int raised = next(peak) * peak;
        CHECK(raised >= -32768 && raised <= 32767);
    }

    // After it the gain comes back a little at a time.
    int before = next(0);
    CHECK(before == 1);
    for (int i = 0; i < 100; i++) {
        int now = next(0);
        CHECK(now >= before);
        before = now;
    }
    CHECK(before == 30);

    std::printf("ThaWakeGain: all checks passed\n");
    return 0;
}
