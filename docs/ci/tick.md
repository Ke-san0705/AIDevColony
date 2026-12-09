# ADC tick の設置とローカル再現

[tick.yml](tick.yml) は、定期起動と手動起動のたびに同じ CLI で tick を1回実行する。毎時17分（UTC）の schedule は遅延・欠落することがある。各 tick は最新の `adc-state` を復元し、期限切れのリースと未処理タスクを再調停する。定期・手動起動は同じ concurrency グループを使用し、実行中のジョブを取り消さない。複数の起動要求が重なった場合、GitHub が保留中の起動を置き換えることがある。

| 上限 | 設定 |
| --- | --- |
| ジョブ全体 | Actions の `timeout-minutes: 30`。セットアップ・取得・保存を含む |
| tick の処理時間 | `backend/policy.toml` の `max_tick_seconds = 900` |
| tick の呼び出し数 | 同ポリシーの `max_provider_calls_per_tick = 20`。実行前に最大必要数を予約する |
| tick のタスク数 | 同ポリシーの `max_tasks_per_tick = 2` |

現行の `tick` は demo モードで mock adapter を使う。Gemini の実呼び出しは0回で、Secrets の登録は不要。

## 本人のブラウザで設置する

1. デフォルトブランチに Issue #50 の変更をマージした後、リポジトリに `adc-state` があるか確認する。未作成の場合は下記の初期化を行う。既存ブランチを使う場合は、その DB に `local-demo` と `demo-implementer` が登録済みであることを確認する。
2. GitHub の **Code → Add file → Create new file** で `.github/workflows/tick.yml` を作成し、[docs/ci/tick.yml](tick.yml) の全文を貼り付ける。デフォルトブランチへ反映する。ブランチ保護が直接コミットを禁止していれば、ブラウザから作業ブランチと PR を作成してマージする。
3. **Actions → ADC tick → Run workflow** でデフォルトブランチを選び、手動起動する。ジョブが成功し、ログに `checkpoint_sequence` が出ること、`adc-state` に `state.sqlite3` のコミットが追加されることを確認する。以降は schedule でも起動する。ジョブは組み込みの `GITHUB_TOKEN` の `contents: write` で state を保存する。リポジトリ設定やブランチルールでこの書き込みが許可されていることを確認する。

### 初回の state 作成

`adc-state` がまだ存在しない場合に、リポジトリルートで実行する。Git のコミット用ユーザー名・メールアドレスと、対象リポジトリに書き込める認証を Git credential helper などで事前に設定する。公開リポジトリの state 履歴には公開可能なデータだけを保存する。

```bash
set -e
seed_dir=$(mktemp -d)
python -m backend seed-demo --db "$seed_dir/seed.sqlite3"
python -m backend tick --state-remote https://github.com/Ke-san0705/AIDevColony.git \
  --db "$seed_dir/seed.sqlite3" --project local-demo --agent demo-implementer \
  --policy backend/policy.toml
rm -r "$seed_dir"
```

このコマンドは初期データを使った最初の tick も実行する。設置後のジョブは seed を渡さず、保存済みの DB から再開する。

## 保存と失敗時の扱い

- 正常終了時は、待機や予算上限による打ち切りも含めて、CLI がチェックポイントを記録する。CLI の終了前に SQLite の WAL を取り込み、差分があれば `adc-state` にコミットして push する。
- 取得・tick・保存のエラーはジョブ失敗として記録される。ログのエラー種別を確認する。例えば `FileNotFoundError` は初回の state が未作成の場合に出る。取得・保存の Git エラーでは認証、ブランチルール、接続を確認する。
- push が競合した場合は CLI が最新の先端を取得して `StateConflict` で終了する。DB のマージや強制上書きはせず、次の schedule または手動起動で最新の state から再調停する。
- runner の中断やハードタイムアウトで保存が完了しなかった場合は、次回はリモートに最後に保存された state から始まる。中断時は push がリモートに届いたかを `adc-state` の履歴で確認する。ジョブからの自己 dispatch は行わない。

## ローカル再現

リポジトリルートで Python 3.12、Git、[actionlint](https://github.com/rhysd/actionlint) を使う。ワークフローをコピーする前に、指定ファイルを直接検査できる。

```bash
actionlint docs/ci/tick.yml
python -m pip install -r backend/requirements.txt
```

以下を Bash で実行する。ローカルの一時 bare リポジトリを保存先にし、Actions と同じ CLI・プロジェクト・エージェント・ポリシーで、別々の Python プロセスから tick を実行する。2回目の起動前に seed を削除する。

```bash
(
  set -euo pipefail
  temp_dir=$(mktemp -d)
  trap 'rm -r "$temp_dir"' EXIT
  remote="$temp_dir/remote.git"
  git init --bare "$remote"
  export GIT_AUTHOR_NAME='ADC local test' GIT_COMMITTER_NAME='ADC local test'
  export GIT_AUTHOR_EMAIL='adc-test@example.invalid'
  export GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

  python -m backend seed-demo --db "$temp_dir/seed.sqlite3"
  python -m backend tick --state-remote "$remote" --db "$temp_dir/seed.sqlite3" \
    --project local-demo --agent demo-implementer --policy backend/policy.toml \
    | tee "$temp_dir/first.json"
  rm "$temp_dir/seed.sqlite3"
  python -m backend tick --state-remote "$remote" \
    --project local-demo --agent demo-implementer --policy backend/policy.toml \
    | tee "$temp_dir/second.json"

  git --git-dir="$remote" log --oneline adc-state
  git --git-dir="$remote" show adc-state:state.sqlite3 > "$temp_dir/saved.sqlite3"

  python - "$temp_dir" <<'PY'
import json
import sqlite3
import sys
from pathlib import Path

root = Path(sys.argv[1])
first = json.loads((root / "first.json").read_text())
second = json.loads((root / "second.json").read_text())
assert first["processed"] == 1
assert second["processed"] == 0 and second["reason"] == "no_candidate"
assert first["tick_id"] != second["tick_id"]
first_seq = first["checkpoint_sequence"]
second_seq = second["checkpoint_sequence"]
assert first_seq < second_seq
with sqlite3.connect(root / "saved.sqlite3") as db:
    checkpoints = db.execute("SELECT sequence FROM checkpoints ORDER BY sequence").fetchall()
    assert checkpoints == [(first_seq,), (second_seq,)]
print(f"adc-state checkpoints: {first_seq} -> {second_seq}")
PY
)
```

2回目は完了済みのタスクを再処理せず、取得した DB に新しいチェックポイントを追加する。この確認は AC-12 の前提で、別々の Actions ジョブを使った実証は P5-03 で行う。
