// Shapes each line of stdin the way Chrome's HarfBuzz does, and reports how much of its work budget is used.
// usage: meter font.ttf [-v] [-g]   one text per line on stdin.   -v: cost per pass   -g: print the glyphs
#include "harfbuzz.cc"
#include <cstdio>
#include <iostream>
#include <string>
#include <vector>
#include <map>
#include <algorithm>
struct State { int last; int current; std::map<int, long> cost; std::map<int,int> order; int n; };
static hb_bool_t on_message (hb_buffer_t *b, hb_font_t *, const char *m, void *data)
{
  State *s = (State *) data; int at;
  if (sscanf (m, "start lookup %d", &at) == 1) { s->last = b->max_ops; s->current = at; if (!s->order.count (at)) s->order[at] = s->n++; }
  else if (sscanf (m, "end lookup %d", &at) == 1) { s->cost[at] += s->last - b->max_ops; }
  return true;
}
int main (int argc, char **argv)
{
  bool verbose = false, glyphs = false;
  for (int i = 2; i < argc; i++) { if (!strcmp (argv[i], "-v")) verbose = true; if (!strcmp (argv[i], "-g")) glyphs = true; }
  hb_blob_t *blob = hb_blob_create_from_file_or_fail (argv[1]);
  if (!blob) { fprintf (stderr, "no font\n"); return 1; }
  hb_face_t *face = hb_face_create (blob, 0);
  hb_font_t *font = hb_font_create (face);
  std::string line;
  while (std::getline (std::cin, line))
  {
    hb_buffer_t *b = hb_buffer_create ();
    hb_buffer_set_cluster_level (b, HB_BUFFER_CLUSTER_LEVEL_MONOTONE_CHARACTERS);
    hb_buffer_add_utf8 (b, line.data (), line.size (), 0, line.size ());
    hb_buffer_guess_segment_properties (b);
    unsigned chars = hb_buffer_get_length (b);
    long budget = std::max (4096l * chars, 65536l);
    State s; s.last = 0; s.n = 0; s.current = -1;
    if (verbose) hb_buffer_set_message_func (b, on_message, &s, nullptr);
    // hb_shape resets the counters when it's done, so watch them from inside, at the last message
    struct Watch { int low; bool failed; } w = {INT_MAX, false};
    if (!verbose) hb_buffer_set_message_func (b, [] (hb_buffer_t *b, hb_font_t *, const char *, void *d) -> hb_bool_t {
      Watch *w = (Watch *) d; w->low = std::min (w->low, b->max_ops); w->failed |= !b->successful; return true; }, &w, nullptr);
    hb_shape (font, b, nullptr, 0);
    long spent = 0;
    if (verbose) for (auto &c : s.cost) spent += c.second; else spent = budget - w.low;
    printf ("%u chars, spent %ld of %ld (%.0f%%)%s, %u glyphs\n", chars, spent, budget, 100. * spent / budget,
            (spent > budget || w.failed) ? " FAILED" : "", hb_buffer_get_length (b));
    if (verbose)
    {
      std::vector<std::pair<long, int>> top; for (auto &c : s.cost) top.push_back ({c.second, c.first});
      std::sort (top.rbegin (), top.rend ());
      for (size_t i = 0; i < top.size () && i < 400; i++) if (top[i].first > 0) printf ("  %d %ld\n", top[i].second, top[i].first);
    }
    if (glyphs)
    {
      unsigned n; auto *info = hb_buffer_get_glyph_infos (b, &n); auto *pos = hb_buffer_get_glyph_positions (b, &n);
      long pen = 0; char name[128];
      for (unsigned i = 0; i < n; i++) {
        hb_font_glyph_to_string (font, info[i].codepoint, name, sizeof name);
        printf ("%s,%u,%ld,%d,%d;", name, info[i].cluster, pen + pos[i].x_offset, pos[i].y_offset, pos[i].x_advance);
        pen += pos[i].x_advance;
      }
      printf ("\n");
    }
    fflush (stdout);
    hb_buffer_destroy (b);
  }
}
