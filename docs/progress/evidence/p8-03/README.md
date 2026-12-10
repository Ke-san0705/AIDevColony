# AC-07 の証拠パック（P8-03 / Issue #85）

**NOT_RUN（監視側 VM での採取待ち）。** この雛形に実測値を記入するのはマージ後の監視側。
対象は demo モード（mock adapter）。停止・再開の指示は独立した DB 接続から
`Coordinator.project_command` に送り、回収、プロセス管理、リース・予約の解放、
チェックポイント保存は製品コードの実経路で確認する。

## 採取手順

1. 監視側の Linux VM でマージ済みのコミットをクリーンなチェックアウトに用意し、
   リポジトリのルートで Python 仮想環境を有効にする。
   `python -m pip install -r tests/requirements.txt` で依存を用意する。
2. Bash で次のコマンドを実行する。テストは pytest の一時ディレクトリに新しい
   SQLite DB を作り、製品の `seed_demo` で coverage タスクを投入する。
   テスト内で起動する worker はこの DB だけを使う。

   ```bash
   evidence_dir="$(mktemp -d)"
   date -u +'%Y-%m-%dT%H:%M:%SZ' | tee "$evidence_dir/run.log"
   git rev-parse HEAD | tee -a "$evidence_dir/run.log"
   env -u GEMINI_API_KEY python -m pytest -q -s --tb=short \
     tests/test_worker.py::test_ac07_demo_worker_stop_reclaim_resume \
     2>&1 | tee -a "$evidence_dir/run.log"
   run_status=("${PIPESTATUS[@]}")
   printf 'pytest exit=%s, tee exit=%s\n' "${run_status[@]}" | tee -a "$evidence_dir/run.log"
   date -u +'%Y-%m-%dT%H:%M:%SZ' | tee -a "$evidence_dir/run.log"
   printf '%s\n' "$evidence_dir/run.log"
   ```

3. `AC-07` で始まる JSON 行と pytest の結果を照合し、下の表を埋める。
   `observed_at` はテスト側の観測時刻、`event_at` は DB イベント時刻（どちらも UTC）。
   `event` 行を sequence 順に照合し、`task.state.changed` の from/to を転記する。
   ログに秘密が含まれていないことを確認してから証拠パックに添付する。
4. 監視側 VM で終了コード 0、1 passed、全観測の証拠がそろった場合に限り、
   監視側が [VALIDATION.md](../../VALIDATION.md) の AC-07 を PASS に更新して証拠を参照する。
   失敗・未実行・記録不足の場合は AC-07 を NOT_RUN のままとし、不足項目を
   VALIDATION.md とこの記録に明記する。

## 実行結果

| 項目 | 記録 |
| --- | --- |
| 実行環境 | ［監視側 VM／Python バージョン］ |
| 実行日時（UTC、開始〜終了） | ［記入］ |
| コミット SHA | ［記入］ |
| コマンド | ［記入］ |
| 終了コード・テスト件数 | ［記入］ |
| ログ | ［run.log のリンク］ |
| 不足項目 | ［未採取項目と理由を記入］ |

## 同一試行での照合

| 観測 | ログ上の根拠 | 実測値 |
| --- | --- | --- |
| 停止前のタスクが RUNNING。worker PID、子 PID、PGID が確認できる | `running` | ［記入］ |
| 停止指示時刻と `system.paused` の時刻・sequence。command=stop、to=STOPPED | `stop_requested`、`stop_committed`、`event` | ［記入］ |
| 子 PID とプロセスグループが猶予内に消滅。残留なし。worker は稼働中 | `child_reaped`、`start` の猶予設定 | ［記入］ |
| 回収時刻。RETRY_WAIT、リース・担当者なし、予約 inactive、チェックポイントの保存 sequence | `reconciled`、`decision.made` と `run.checkpointed` の `event` | ［記入］ |
| 停止維持の観測区間。区間中の新規取得 0 件 | `held_stopped`、停止から再開までの `event` | ［記入］ |
| 明示 resume の指示時刻、`system.resumed` の時刻・sequence | `resume_requested`、`resume_committed`、`event` | ［記入］ |
| 同じタスクを 1 回だけ再取得し SUCCEEDED。再開後の子 PID・PGID、完了チェックポイント | `retry_child`、`completed`、`task.claimed` と `task.state.changed` の `event` | ［記入］ |
| イベント sequence 列（時刻・種別・タスク ID） | `event` | ［記入またはログの該当範囲］ |
| タスク状態遷移（sequence・時刻・from → to） | `task.state.changed` の `event` | ［記入］ |
