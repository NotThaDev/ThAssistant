#ifndef THA_LEVEL_H
#define THA_LEVEL_H

#include <cstdint>

// When the volume and brightness slider shows, and from which value it moves. Without LVGL or ESP-IDF, so
// firmware/tests/test_level.cc runs it on a computer. Not thread safe: ThaDisplay owns it and holds the display lock.
class ThaLevel {
public:
    enum class Kind { kVolume, kBrightness };
    static constexpr int64_t kShowMs = 2700;  // 0.2 s to come in, 0.5 s to move, 2 s still

    // Call it at every frame. True when a value has changed: kind(), from() and to() say how.
    // The first call only takes the values. If both change together, the brightness shows.
    bool Update(int64_t now_ms, int volume, int brightness) {
        const int old_volume = volume_, old_brightness = brightness_;
        volume_ = volume;
        brightness_ = brightness;
        const bool changed = old_volume >= 0 && (volume != old_volume || brightness != old_brightness);
        if (changed) {
            kind_ = brightness != old_brightness ? Kind::kBrightness : Kind::kVolume;
            from_ = kind_ == Kind::kBrightness ? old_brightness : old_volume;
            hide_at_ms_ = now_ms + kShowMs;
        }
        visible_ = now_ms < hide_at_ms_;
        return changed;
    }

    bool visible() const { return visible_; }
    Kind kind() const { return kind_; }
    int from() const { return from_; }
    int to() const { return kind_ == Kind::kBrightness ? brightness_ : volume_; }

private:
    int volume_ = -1, brightness_ = -1;  // -1 before the first call
    Kind kind_ = Kind::kVolume;
    int from_ = 0;
    int64_t hide_at_ms_ = 0;
    bool visible_ = false;
};

#endif  // THA_LEVEL_H
