#!/usr/bin/env node
// Says whether a site may go live. Usage: node can-publish.js <repo folder>
// Yes only when website-plan.md records the owner's approval of a commit, the checks passed on that commit,
// and nothing but the plan and docs/ has changed since. Exit 0 = yes, 1 = no.
const fs = require('fs'), path = require('path'), cp = require('child_process');
const repo = path.resolve(process.argv[2] || '.'), why = [];
const read = f => { try { return fs.readFileSync(path.join(repo, f), 'utf8'); } catch { return ''; } };
const git = (...a) => cp.spawnSync('git', a, { cwd: repo, encoding: 'utf8' });
const same = (c, what) => {
  if (git('cat-file', '-e', c + '^{commit}').status) return why.push(`${what} names commit ${c}, which is not in this repo.`);
  if (git('diff', '--quiet', c, '--', '.', ':!website-plan.md', ':!docs').status) why.push(`The site changed after ${what.toLowerCase()} (${c}).`);
  if (git('ls-files', '--others', '--exclude-standard', '--', '.', ':!website-plan.md', ':!docs').stdout.trim()) why.push('There are new files that are not saved in git.');
};
const plan = read('website-plan.md'), report = read('docs/check-report.md');
const field = n => (plan.match(new RegExp(`^- ${n}:[ \\t]*(.*)$`, 'mi')) || [])[1]?.trim() || '';
if (!plan) why.push('There is no website-plan.md.');
else {
  const c = field('Approved commit'), clean = s => s.replace(/[`*]/g, '');
  if (!/^yes\b/i.test(field('Owner approved'))) why.push('The owner has not approved the preview ("Owner approved" is not yes).');
  if (!/^yes\b|^not needed\b/i.test(field('Client approved'))) why.push('The client\'s approval is not recorded.');
  if (!/\d{4}-\d{2}-\d{2}/.test(field('Approval date'))) why.push('The approval has no date.');
  if (!/^https:\/\//.test(clean(field('Preview link')))) why.push('There is no preview link.');
  if (!/^[0-9a-f]{7,40}$/i.test(clean(c))) why.push('The approval does not name a commit.'); else same(clean(c), 'Approval');
}
if (!/^Result: PASS$/m.test(report)) why.push('docs/check-report.md does not show a pass.');
else if (/plus unsaved changes/.test(report)) why.push('The checks ran on unsaved changes. Commit, then run them again.');
else { const c = (report.match(/^Commit: ([0-9a-f]{7,40})$/m) || [])[1]; if (c) same(c, 'The check'); else why.push('The check report does not name a commit.'); }
console.log(why.length ? 'NOT READY TO PUBLISH\n' + [...new Set(why)].map(x => '- ' + x).join('\n') : 'READY TO PUBLISH: approved, checked and unchanged since.');
process.exit(why.length ? 1 : 0);
