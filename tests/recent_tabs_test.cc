#include "../src/recent_tabs.h"
#include <cassert>

int main() {
  browsr::RecentTabs recent;
  for (int id = 1; id <= 8; ++id) recent.Activate(id);
  assert(recent.Step(1) == 7);
  assert(recent.Step(1) == 6);
  assert(recent.Step(1) == 5);
  assert(recent.Step(1) == 4);
  assert(recent.Step(1) == 8);
  recent.Cancel();
  assert(recent.Step(-1) == 4);
  recent.Remove(4);
  assert(recent.Step(1) == 7);
  assert(recent.Commit() == 7);
  assert(recent.Step(1) == 8);
}
