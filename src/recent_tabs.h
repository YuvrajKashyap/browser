// SPDX-License-Identifier: GPL-3.0-only
#pragma once

#include <algorithm>
#include <optional>
#include <vector>

namespace browsr {

// One instance per switching context. A held gesture owns a stable candidate
// list until commit. The caller activates a real tab only after commit.
class RecentTabs {
 public:
  void Activate(int id) {
    Remove(id);
    history_.insert(history_.begin(), id);
  }

  void Remove(int id) {
    if (std::find(candidates_.begin(), candidates_.end(), id) != candidates_.end())
      Cancel();
    history_.erase(std::remove(history_.begin(), history_.end(), id), history_.end());
  }

  std::optional<int> Step(int direction) {
    if (history_.empty()) return std::nullopt;
    if (candidates_.empty()) {
      const auto count = std::min<size_t>(5, history_.size());
      candidates_.assign(history_.begin(), history_.begin() + count);
      cursor_ = 0;
    }
    const auto count = candidates_.size();
    cursor_ = (cursor_ + (direction < 0 ? count - 1 : 1)) % count;
    return candidates_[cursor_];
  }

  std::optional<int> Commit() {
    if (candidates_.empty()) return std::nullopt;
    const int selected = candidates_[cursor_];
    Cancel();
    Activate(selected);
    return selected;
  }

  void Cancel() { candidates_.clear(); }

 private:
  std::vector<int> history_;
  std::vector<int> candidates_;
  size_t cursor_ = 0;
};

}  // namespace browsr
