import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const git = (...args) => execFileSync('git', args, { encoding: 'utf8' });
const dependencies = /(^|\/)(package(?:-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|Cargo\.(toml|lock)|deno\.lock|requirements\.txt|Package\.resolved)$/;
const product = ['plugins/', '.claude-plugin/'];

function affectsProduct(path) {
  if (/(^|\/)(__tests__|__mocks__|tests?|Tests|fixtures|vendor|node_modules)\/|(^|\/)test_[^/]+\.py$|[._](test|spec)\.[cm]?[jt]sx?$/.test(path)) return false;
  return dependencies.test(path) || product.some(part => part.endsWith('/') ? path.startsWith(part) : path === part);
}

function checkChangelog(base, merge, head, author) {
  const changed = git('diff', '--name-only', '-z', '--no-renames', base, merge, '--').split('\0').filter(Boolean);
  if (author?.type === 'Bot' && author.login === 'dependabot[bot]' &&
      changed.every(path => dependencies.test(path))) return 'Dependabot dependency update';
  if (!changed.some(affectsProduct)) return 'No product paths changed';

  const message = git('log', '-1', '--format=%B', head);
  if (/^No changelog needed, because[ \t]+[^\r\n]*[\p{L}\p{N}]/imu.test(message)) return 'Reason in the PR head commit';

  const patch = git('diff', '--no-ext-diff', '--no-color', '-U0', base, merge, '--', 'CHANGELOG.md');
  if (/^\+[ \t]*[-*][ \t]+[^\r\n]*[\p{L}\p{N}]/mu.test(patch)) return 'New entry in CHANGELOG.md';
  throw new Error('Changelog required. Add a new bullet to CHANGELOG.md explaining what changed and why. ' +
    'For internal work, put a line like "No changelog needed, because this only reorganizes imports" in the latest commit message.');
}

const { pull_request: pr } = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const parents = git('show', '-s', '--format=%P', 'HEAD').trim().split(' ');
const [base, head] = parents;
if (parents.length !== 2 || head !== pr?.head?.sha) throw new Error('Expected the GitHub PR merge and its two parents');
console.log(checkChangelog(base, 'HEAD', head, pr.user));
