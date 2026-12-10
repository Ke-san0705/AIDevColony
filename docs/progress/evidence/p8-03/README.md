# AC-07 の証拠パック（P8-03 / Issue #85）

**PASS（監視側 VM で採取済み、2026-12-10）。** マージ済みコミット `71f27d2ac97cf00ef856a2543a3a7b008faaed14` で監視側が実行し、全観測を同一試行で確認した。生ログは [run.log](run.log)（秘密情報なし確認済み）。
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
| 実行環境 | 監視側 VM（Linux 7.0.0-56-generic x86_64）／Python 3.12.3 |
| 実行日時（UTC、開始〜終了） | 2026-12-10T13:37:32Z〜2026-12-10T13:38:05Z |
| コミット SHA | 71f27d2ac97cf00ef856a2543a3a7b008faaed14（PR #91 マージ済み main） |
| コマンド | `env -u GEMINI_API_KEY python -m pytest -q -s --tb=short tests/test_worker.py::test_ac07_demo_worker_stop_reclaim_resume` |
| 終了コード・テスト件数 | pytest exit=0、1 passed in 33.16s |
| ログ | [run.log](run.log) |
| 不足項目 | なし（全観測を採取） |

## 同一試行での照合

| 観測 | ログ上の根拠 | 実測値 |
| --- | --- | --- |
| 停止前のタスクが RUNNING。worker PID、子 PID、PGID が確認できる | `running` | 2026-12-10T13:37:33.634148+00:00、worker PID 73401、子 PID 73407、PGID 73407、タスク demo-add-double-coverage、RUNNING |
| 停止指示時刻と `system.paused` の時刻・sequence。command=stop、to=STOPPED | `stop_requested`、`stop_committed`、`event` | 指示 13:37:33.634225+00:00、`system.paused` sequence 13、event_at 13:37:33.634963+00:00、command=stop、RUNNING→STOPPED |
| 子 PID とプロセスグループが猶予内に消滅。残留なし。worker は稼働中 | `child_reaped`、`start` の猶予設定 | 猶予 3 秒に対し停止から 0.243 秒で子 PID 73407・PGID 73407 消滅（pid_absent/group_absent/worker_has_no_task_child すべて true）、worker 稼働継続 |
| 回収時刻。RETRY_WAIT、リース・担当者なし、予約 inactive、チェックポイントの保存 sequence | `reconciled`、`decision.made` と `run.checkpointed` の `event` | 13:37:33.886962+00:00 に RETRY_WAIT、リース・担当者なし、予約 inactive。`task.state.changed` RUNNING→RETRY_WAIT sequence 14、`decision.made`（reason=project_stop）sequence 15、`run.checkpointed` sequence 16（13:37:33.871095+00:00） |
| 停止維持の観測区間。区間中の新規取得 0 件 | `held_stopped`、停止から再開までの `event` | 1.009 秒の観測区間で状態 STOPPED 維持、新規 claim 0 件（sequence 13〜17 の間に task.claimed なし） |
| 明示 resume の指示時刻、`system.resumed` の時刻・sequence | `resume_requested`、`resume_committed`、`event` | 指示 13:37:34.896008+00:00、`system.resumed` sequence 17、event_at 13:37:34.896845+00:00、STOPPED→RUNNING |
| 同じタスクを 1 回だけ再取得し SUCCEEDED。再開後の子 PID・PGID、完了チェックポイント | `retry_child`、`completed`、`task.claimed` と `task.state.changed` の `event` | 再取得は `task.claimed` sequence 20 の 1 件のみ。再開後の子 PID 73412・PGID 73412。INTEGRATING→SUCCEEDED sequence 32、完了チェックポイント sequence 33（reason=task_complete）、再開後の子グループ消滅確認 |
| イベント sequence 列（時刻・種別・タスク ID） | `event` | sequence 1〜33 を [run.log](run.log) の `event` 行に全件記録（全イベント schema_version=1・mode=demo） |
| タスク状態遷移（sequence・時刻・from → to） | `task.state.changed` の `event` | seq 9 PROPOSED→READY、seq 11 CLAIMED→RUNNING、seq 14 RUNNING→RETRY_WAIT、seq 19 RETRY_WAIT→READY、seq 21 CLAIMED→RUNNING、seq 24 RUNNING→VERIFYING、seq 26 VERIFYING→REVIEWING、seq 30 REVIEWING→INTEGRATING、seq 32 INTEGRATING→SUCCEEDED（時刻は run.log 参照） |
