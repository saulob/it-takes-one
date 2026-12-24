const OPEN = new Set(['new', 'investigating', 'awaiting_player_test']);
const START_TYPES = new Set(['startup', 'black_screen', 'freeze', 'script_cache']);

const count = (reports, matches) => reports.filter(matches).length;

function countBy(reports, field) {
  const counts = new Map();
  for (const report of reports) {
    const value = report[field] || 'unknown';
    counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return [...counts].map(([value, total]) => ({ value, count: total })).sort((a, b) => b.count - a.count || a.value.localeCompare(b.value));
}

export function reportStats(reports) {
  return {
    total: reports.length,
    new: count(reports, (r) => r.status === 'new'),
    investigating: count(reports, (r) => r.status === 'investigating'),
    resolved: count(reports, (r) => !OPEN.has(r.status)),
    awaiting_feedback: count(reports, (r) => r.player_feedback === 'pending'),
    still_happening: count(reports, (r) => r.player_feedback === 'not_fixed'),
    with_crash: count(reports, (r) => Boolean(r.crashed) || r.dump_status === 'stored'),
    startup: count(reports, (r) => START_TYPES.has(r.problem_type)),
    script_cache: count(reports, (r) => r.problem_type === 'script_cache'),
    by_status: countBy(reports, 'status'),
    by_mod_version: countBy(reports, 'mod_version'),
    by_game_version: countBy(reports, 'game_version'),
    by_chapter: countBy(reports, 'chapter'),
    by_problem_type: countBy(reports, 'problem_type'),
  };
}
