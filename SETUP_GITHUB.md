# GitHub（ynosis-lab）へ初回 push

ローカルはコミット済み。`origin` は `https://github.com/ynosis-lab/ynosis-agent.git` です。

## 1. 組織に空リポジトリを作る

1. [ynosis-lab の Repositories](https://github.com/orgs/ynosis-lab/repositories) → **New repository**
2. **Repository name**: `ynosis-agent`
3. **Visibility**: Private 推奨（公開 PyPI/npm はレジストリ経由のまま）
4. **README / .gitignore / license は追加しない**（ローカルに既にあるため）

## 2. push

```bash
cd /Users/meitoma/mySystems/ynosis-agent
git push -u origin main
```

`gh` を使う場合（未導入のときは上記 Web のみで可）:

```bash
gh auth login
gh repo create ynosis-lab/ynosis-agent --private --source=. --remote=origin --push
```

（既に `origin` と初回コミットがある場合は `gh repo create ...` ではなく Web 作成後に `git push` のみ。）