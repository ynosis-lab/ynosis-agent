/** difflib.SequenceMatcher.ratio 相当（2*M/T）。 */

function lcsLength(a, b) {
  const m = a.length;
  const n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = 1; i <= m; i += 1) {
    for (let j = 1; j <= n; j += 1) {
      if (a[i - 1] === b[j - 1]) dp[i][j] = dp[i - 1][j - 1] + 1;
      else dp[i][j] = Math.max(dp[i - 1][j], dp[i][j - 1]);
    }
  }
  return dp[m][n];
}

export function sequenceRatio(a, b) {
  if (!a || !b) return 0;
  const matches = lcsLength(a, b);
  return (2 * matches) / (a.length + b.length);
}
