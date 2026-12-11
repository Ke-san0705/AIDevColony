# ADC 運用手順

切替後の運用は [常駐 demo worker](#常駐-demo-worker-p8-05) を参照する。

切替前の方式 A は、1 回の起動で有限の tick を実行し、SQLite を `adc-state` に保存する。
UI は観察用。起動・停止・再開は権限を持つ運用者が行う。
設計根拠は [設計書 §9.2](DESIGN.md#92-adcの稼働方式) と
[ADR-002](adr/adr-002-persistent-store.md) を参照。

## 起動（旧 tick）

1. リポジトリルートで Python 3.12 と Git を用意し、`python -m pip install -r backend/requirements.txt` を実行する。Git のコミット用 identity と state の読み書き権限を設定する。
2. 初回だけ [tick 設置手順の state 初期化](ci/tick.md#初回の-state-作成) を実行する。既存の `adc-state` がある場合はその DB を引き継ぐ。
3. ワークフロー設置前は次のコマンドで手動起動する。設置後は GitHub の **Actions → ADC tick → Run workflow** からデフォルトブランチを選ぶか、毎時 17 分 UTC の定期起動を待つ。設置は [ブラウザでの手順](ci/tick.md#本人のブラウザで設置する) を参照する。

```sh
export ADC_STATE_REMOTE=https://github.com/Ke-san0705/AIDevColony.git
python -m backend tick --state-remote "$ADC_STATE_REMOTE" \
  --project local-demo --agent demo-implementer --policy backend/policy.toml
```

終了コード、`tick_id`、`reason`、`checkpoint_sequence`、`adc-state` の先端 SHA を確認する。
空キューの `WAITING / no_candidate` は正常。現行の tick はデモ用で、Gemini の資格情報は不要。
定期起動は遅延・欠落する場合がある。必要なら手動で 1 回起動する。
ジョブの上限は 30 分、tick の時間上限は 900 秒、処理は 1 tick あたり最大 2 タスク。
呼び出し数などの制限は [ポリシー](../backend/policy.toml) を参照。

## 停止（旧 tick）

1. Actions を利用中なら ADC tick ワークフローを無効化し、保留中の起動を取り消す。ローカルで起動している場合は追加の起動を止める。
2. 実行中の tick が終了して state 保存を完了するまで待つ。緊急時は対象 Actions run をキャンセルする。ローカルでは運用者が起動した対象プロセスを終了し、所有する子プロセスの残留を確認する。中断時は最終 push の成否を確認する。
3. 単一の運用者が最新の state に対して、下記の操作を `stop` で実行する。出力の `system.paused`、`command=stop`、`to=STOPPED` と、リモートの新しい state コミットを照合する。停止状態では次の tick は `project_inactive` を返し、新規タスクを取得しない。

停止フラグは新規作業の受付を制御する。実行中のジョブや子プロセスの回収は手順 2 で行う。
専用の停止・再開 CLI はないため、以下は既存の state 同期と Coordinator を使う運用者向けの操作。
ローカルと Actions の state 書き込みを重ねない。

```sh
python - "$ADC_STATE_REMOTE" local-demo stop <<'PY'
import sys
from uuid import uuid4

from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.state_sync import synced_database
from backend.tick import reduce_tick

remote, project, command = sys.argv[1:]
if command not in {"stop", "resume"}:
    raise SystemExit("expected stop or resume")

with synced_database(remote, None) as path:
    coordinator = Coordinator(EventStore(path, reduce_tick), project)
    event = coordinator.project_command(command, idempotency_key=f"operator:{uuid4()}")

print(event.model_dump_json())
PY
```

## 再開（旧 tick）

1. 停止理由が解消したこと、前回ジョブが終了したこと、リモートの先端と保留タスクを確認する。予算枯渇・認証障害・重大なポリシー違反では原因を解消するまで運転を保留する。
2. 権限を持つ運用者が上のコマンド末尾の引数を `resume` に変更して実行する。`system.resumed` と `to=RUNNING` が保存されたことを確認する。`BUDGET_EXHAUSTED` や `DEGRADED` からの直接再開は拒否されるため、障害の回復を先に行う。
3. Actions を無効化していた場合は有効化し、手動または定期起動を 1 回確認する。設置前はローカルの起動コマンドを使う。保存済み sequence の続きから進み、適格な課題があれば取得することを確認する。

## 障害時の対応（旧 tick）

| 症状 | 確認と対応 |
| --- | --- |
| 取得失敗・`FileNotFoundError` | リモート URL、`refs/heads/adc-state`、`state.sqlite3` を確認する。初回のみ初期化する。 |
| push 失敗・`StateConflict` | リモート先端と、その DB のイベント・チェックポイントを確認する。競合時は勝者の最新 state から次の tick を起動する。停止・再開操作の競合では現在の組織状態を確認してから操作を再実行する。認証エラーでは credential helper、Actions の `contents: write`、ブランチルールを確認する。 |
| runner 中断・ハードタイムアウト | run/job ID、終了理由、最後の state SHA を採取する。次回は最後に push 済みの DB から開始し、期限切れリースを再調停する。外部操作の途中で止まった場合は、再実行前に Git や provider の記録と保存済み状態を照合する。 |
| 予算・期限・資格情報 | `reason`、予約、時刻を確認し、予算の回復や期限切れ予約の整理を待つ。任意の live 検証で必要な場合のみ、許可された環境に `GEMINI_API_KEY` を Secrets または環境変数で設定する。 |
| SQLite の破損・状態不整合 | 起動を停止し、先端 SHA と DB を保全する。過去の state スナップショットを作業用コピーとして取得し、`PRAGMA integrity_check`、イベントの先端 sequence、チェックポイントと再生結果を確認する。復元前に外部成果物と失われるイベントを照合し、運用者が復元範囲を決定する。 |

## state ブランチ

Git の `adc-state` は運用データ専用。コードはデフォルトブランチから実行する。
state 同期は取得時の先端を親にして `state.sqlite3` を保存する。
手動の強制 push、履歴の書き換え、SQLite のバイナリマージ、コードブランチへのマージは避ける。
Actions のキャッシュや一時成果物は補助資料として扱う。
保存・監査の対象はコミット SHA、イベント ID、sequence、チェックポイントと終了結果。
公開リポジトリの履歴には公開可能なデータのみを保存し、キーの値を DB、ログ、PR に記録しない。

確認済みの操作と未検証の範囲は [P5 証拠パック](progress/evidence/p5-06/README.md) を参照。

## 常駐 demo worker の状態同期（P8-04）

監視 VM の永続領域に正本 DB を配置する。既定は
`~/.local/state/ai-dev-colony/state.sqlite3`。別の DB は `--db` で指定する。
worker は同じ DB の二重起動を `flock` で拒否し、SQLite を WAL モードで使う。
切替前の検証には別 DB とテスト用の bare Git リポジトリを使う。
初回移行は [切替順序](#切替順序) に従う。

### 復元と起動

1. 障害復旧では監視側で worker とローカル DB の書き込みを停止し、
   残っている DB、WAL、SHM、`.adc-state-tip` を保全する。
   初回移行では [切替順序](#切替順序) に従って最後の tick の完了を確認する。
2. 最新の `adc-state` スナップショットを新規パスに復元する。
   `restore-state` は取得したコミットの DB を検査して配置し、同じコミットの SHA を
   JSON の `state_tip` に出力する。既存 DB や WAL などの sidecar があるパスへの復元は拒否する。

   ```sh
   ADC_DB="$HOME/.local/state/ai-dev-colony/state.sqlite3"
   python -m backend restore-state --state-remote "$ADC_STATE_REMOTE" --db "$ADC_DB"
   ```

3. 復元 DB の組織状態、checkpoint sequence、タスク状態を直前の運用記録と照合する。
   復旧の粒度は **スナップショットの同期頻度**。最後に公開に成功した時点より後の
   イベントは失われる。未同期の操作を再実行する前に外部成果物と監査記録を照合する。
4. 直接起動の場合は Git のコミット用 identity とリモートへの書き込み権限を用意し、復元コマンドが
   出力した SHA を `ADC_RESTORED_TIP` に設定して監視 VM で起動する。

   ```sh
   python -m backend worker --db "$ADC_DB" --state-remote "$ADC_STATE_REMOTE" \
     --state-tip "$ADC_RESTORED_TIP"
   ```

   再起動時は `--state-tip` を省略する。worker が DB の隣に保存した
   `<DB名>.adc-state-tip` を使う。空の検証用リモートへの初回公開では、デモ用 DB を
   `seed-demo` で作成して `--state-tip absent` を指定する。ローカルだけのデモでは
   `--state-remote` を省略できる。

### 公開と競合対応

運用者の停止・一時停止・再開操作は、監視 VM のローカル DB に対して
`Coordinator.project_command` で行う。worker は起動時、これらの操作後、タスク完了後に
同期を予約する。実行中の子プロセスが片付いた後にチェックポイントを作成し、
`state.sqlite3` だけを `adc-state` に公開する。公開試行の最短間隔は既定 30 秒で、
`--state-sync-seconds` で変更できる。間隔内の複数のイベントは次回の同期にまとめる。
通信障害や子プロセスの実行により実際の同期間隔は延びる。worker プロセスを終了する前に、
必要な停止イベントとチェックポイントがリモートに反映されたことを確認する。

DB に保存する情報は既存の v1 イベントと運用状態に限る。WAL、ロック、
tip 管理ファイル、環境変数や認証情報は公開対象に含めない。
リモート URL に認証情報を埋め込まず、キーは環境変数から渡す。

起動時または公開時に tip の不一致を検知すると、worker はリモートの更新を拒否し、
ローカル DB に `system.degraded`（`reason=state_sync_conflict`）を記録して新規受付を
閉じ、`StateConflict` で終了する。再起動でも保存済みの tip を使用する。
push 成功とローカルへの tip 記録の間で異常終了した場合も、不一致として扱う。

競合時は監視側がローカル DB と `adc-state` の双方のイベント列を保全し、先端 SHA、
checkpoint sequence、最後の書き込み手を照合する。旧 tick などの原因を解消し、
採用する履歴を決めてから復元・再開する。新しい SHA を古い DB の tip として
設定する方法や強制 push による復旧は避ける。

## 常駐 demo worker（P8-05）

[設計の判断 5・6](design/p8-design-2026-12-10.md#判断5移行は検証切替旧経路停止の順序を守る)
に従い、監視側 VM で単一の demo worker を運用する。検証・設置・切替は監視側が実施する。
監督方式の検証は 2026-12-10 に監視側 VM で実施し、system manager 方式が**成立**した（下記実施記録）。切替は 2026-12-11 00:41〜00:43 JST（2026-12-10T15:41〜15:43Z）に本人の承認を得て実施済み（下記実施記録）。ただし監視 VM に Git の push 認証情報が無いため、worker は `--state-remote` を省略してローカル DB のみを正本として常駐しており、adc-state への公開は認証情報を用意できた時点で有効化する後段作業（未有効化）。

### 監督方式の検証（別 DB）

1. 監視側 VM の永続領域にマージ済みコードのチェックアウトと Python 3.12 の venv を用意し、
   `backend/requirements.txt` の依存を揃える。
   [ユニット](../deploy/systemd/adc-worker.service) の `adc` および `/home/adc/...` は配置例。
   インストールするコピーで `User=`、`WorkingDirectory=`、`ExecStart=` の Python・DB・
   ポリシーの絶対パスを実際の値に置き換える。実行ユーザーで DB ディレクトリへの書き込み、
   venv の実行、Git のコミット用 identity と非対話認証を確認する。秘密の値は環境変数からのみ渡し、
   ユニット本文・CLI 引数・URL・ログ・実施記録に記載しない。demo worker に Gemini キーは不要。
2. 本番 tick と代替起動ジョブを稼働させたまま、実行ユーザーで別 DB とローカルの bare Git
   リポジトリを用意する。下記は Bash の例。リポジトリルートで venv を使い、
   `ADC_STATE_REMOTE` には認証情報を含まない本番 URL を設定しておく。

   ```bash
   test_dir="$(mktemp -d)"
   git init --bare "$test_dir/state.git"
   git --git-dir="$test_dir/state.git" fetch --no-tags -- "$ADC_STATE_REMOTE" refs/heads/adc-state
   git --git-dir="$test_dir/state.git" update-ref refs/heads/adc-state FETCH_HEAD
   python -m backend restore-state --state-remote "$test_dir/state.git" --db "$test_dir/state.sqlite3"
   ```

   各コマンドの成功を確認してから進む。復元結果の `state_tip` を記録し、
   下記の「切替順序」4 と同じ方法で **検証 DB** の隣に保存する。
   `adc-worker-verify.service` として用意したコピーの `--db` と `--state-remote` が
   両方とも検証先の絶対パスになっていることを確認してから起動する。
3. `systemctl --version`、`ps -p 1 -o comm=`、`systemctl get-default`、
   `systemctl show --property=SystemState`、`systemctl --user get-default` を実行し、
   終了コードと結果を記録する。2026-12-10 の既知の観測は systemd 255、最小構成の
   `default.target`、user バス接続不可（`Failed to connect to bus: No medium found`）。
   これは検証手順を実行した結果ではない。
4. guest の system manager が応答し、監視側に設置・操作権限がある場合は、
   検証用ユニットを `/etc/systemd/system/` に配置し、`sudo systemctl daemon-reload`、
   `sudo systemctl start adc-worker-verify.service` を実行する。
   実行ユーザーの user manager が利用でき、ログアウト後も稼働できる構成
   （`loginctl show-user "$(id -un)" -p Linger` と再ログイン後の稼働で確認）なら、
   `User=` と system manager 用の `network-online.target` への依存を外したコピーを
   `~/.config/systemd/user/` に配置し、`systemctl --user daemon-reload`、
   `systemctl --user start adc-worker-verify.service` を使う。実際の起動ターゲットが
   配布版の `default.target` と異なる場合は `WantedBy=` を調整する。
5. 選んだ manager の `systemctl show adc-worker-verify.service -p ActiveState -p MainPID -p NRestarts -p Result`
   と `journalctl -u adc-worker-verify.service`（user manager なら `journalctl --user --user-unit=adc-worker-verify.service`）
   で、起動・実行ユーザー・ログを確認する。検証 DB に対してのみ以下を観測する。

   - 子の実行がない状態で検証用の親プロセスを SIGKILL し、`RestartSec` 後に
     `MainPID` が変わり、`NRestarts` が増え、同じ DB で稼働を続けることを確認する。
   - 実子が動いている状態で同じ manager の `systemctl stop adc-worker-verify.service` を実行する。
     子 PID・プロセスグループの消滅と、製品側の `worker_shutdown` による
     `RETRY_WAIT`・リース／予約解放・checkpoint 保存を DB で確認する。
     別の検証 DB に demo タスクを用意する場合は `seed-demo` を使う。
     子の実行時間が短い場合は検証ユニットにだけ `ADC_WORKER_DEMO_DELAY_SECONDS=30` を設定する。
     停止がタイムアウトせず、明示 stop 後に再起動しないことを journal と manager で確認する。
     `KillMode=control-group` は停止時に cgroup 全体へ TERM を送り、タイムアウト時の残留も回収する。
     親による調停・保存の証拠には、cgroup が空になった観測に加えて DB の結果を使う。
     配布版の `TimeoutStopSec=300s` は子の TERM 猶予（10 秒）、回収・SQLite 調停、
     アイドル時に進行中の同期に余裕を取った値。実測の停止時間とタイムアウトの有無を記録する。
6. 検証ユニットを停止・撤去して daemon-reload し、親と子が残っていないことを確認する。
   別の管理方式を採る場合も、起動・再起動・停止・ログを同じ別 DB で検証する。
   利用可能な方式が成立すれば方式と証拠を「成立」と記録する。成立しない場合は理由を
   `BLOCKED` と記録し、切替時は監視側が直接起動して PID・稼働・ログを管理する。
   直接起動には監督による自動再起動がない。AC-07 の製品側の回収の判定は監督の判定と分ける。

### 切替順序

1. **別 DB で検証する。** 上記の結果を記録し、検証用 worker が終了したことを確認する。
   この時点の正本は本番の `adc-state`。
2. **代替起動ジョブを停止する。** 監視側で新規の代替起動を止め、切替中は手動 tick も起動しない。
3. **最終 tick の完了を確認する。** 代替ジョブと Actions の実行中・保留中の tick を確認し、
   最終 run の正常終了、state 保存、`checkpoint_sequence` とリモート tip を記録する。
   保留・実行中の tick が残っている間は移行しない。
4. **最新 tip から正本 DB を配置する。** 上の `restore-state` を本番 URL と永続領域の新規 DB
   パスで実行する。出力の `state_tip` が手順 3 の SHA と一致することを確認する。
   変わっていれば追加の tick や書き込みを調査し、手順 3 に戻って新規パスへ取り直す。
   起動前の DB の integrity、組織状態、checkpoint sequence、各タスクの状態を記録する。
   systemd 起動では、復元した DB の隣に同じ SHA を初回の期待 tip として保存する。
   差し替えや再起動時に最新のリモート SHA を書き直す操作には使わない。

   ```bash
   # ADC_DB は復元先、ADC_RESTORED_TIP は restore-state が返した照合済みの SHA。
   (umask 077 && set -o noclobber &&
     printf '%s\n' "${ADC_RESTORED_TIP:?}" > "${ADC_DB:?}.adc-state-tip")
   ```

5. **worker を起動する。** 成立した manager に本番名 `adc-worker.service` で設置し、
   `daemon-reload` の後、`start adc-worker.service` を実行する。
   監督が `BLOCKED` の場合は同じ永続チェックアウト・venv・引数で直接起動し、出力先を監視側で管理する。
   保存済み tip を使うので、どちらも `--state-tip` は省略する。直接起動とユニットを併用しない。
6. **状態の一致を確認する。** 起動直後に手順 4 と同じ項目を取り、最終 tick のスナップショットと
   照合する。既にタスク実行や期限切れリース回収で進んでいる場合は、増分のイベント sequence と
   遷移を追って、切替元の状態から連続していることを確認する。STOPPED なら停止を維持する。
   説明できない差異や `StateConflict` があれば worker を停止して DB と tip を保全し、
   「公開と競合対応」に従う。稼働確認後に自動起動を採用する場合は、選んだ manager で
   `enable adc-worker.service` と `is-enabled adc-worker.service` を実行する。
7. **旧経路を整理する。** worker の稼働と状態の連続性を確認してから停止済みの代替ジョブを削除する。
   GitHub Actions の tick schedule 無効化は本人のブラウザ作業であり任意。実施有無を記録し、
   手動 tick を再開しない。schedule が残る場合は将来の発火・キュー遅延・手動操作で二重稼働する
   リスクがある。ローカルの `flock` は別 DB で動く tick には効かず、双方が公開前に作業を実行
   し得る。Git の lease と期待 tip の照合で履歴の上書きを防ぎ、worker が不一致を検知した時点で
   `system.degraded`（`reason=state_sync_conflict`）を記録して新規受付を停止する。
   journal の `StateConflict`、DB のイベント、Actions の run とリモート tip を突き合わせる。
   systemd が異常終了後に再起動しても保存済み tip で照合するため、競合を解消するまでは手動で
   サービスを停止し、双方の履歴と外部成果物を保全する。

状態照合には、DB を読み取り専用で開いて以下を同一トランザクションで取得する。
DB の書き込みは worker と権限のある運用者によるローカル DB 上の
`Coordinator.project_command` に限る。組織の停止・再開は `stop`／`resume` を明示して行う。
サービスの停止はプロセスの終了操作であり、組織を STOPPED にする操作とは別に記録する。

```sql
BEGIN;
PRAGMA integrity_check;
SELECT project_id, state FROM projects ORDER BY project_id;
SELECT project_id, MAX(sequence) FROM checkpoints GROUP BY project_id ORDER BY project_id;
SELECT project_id, task_id, state, assignee, lease FROM tasks ORDER BY project_id, task_id;
COMMIT;
```

### VM 置換後の復旧と UI

- 永続領域の DB と sidecar、チェックアウト、venv、配布ユニットを確認する。
  DB が失われていたら「復元と起動」で最後に公開されたスナップショットを復元する。
  DB の integrity、checkpoint sequence、組織／タスク状態と期待 tip を照合したうえで起動し、
  STOPPED の維持（明示 resume まで新規取得なし）と、対象があれば期限切れリースの回収を確認する。
- 置換前に稼働していた子プロセスは消滅しているため、旧 VM での回収や停止前の実行状況は
  復旧試験からは確認できない。残ったタスクはリース期限切れで調停する。
  旧 VM の enable 状態が引き継がれる保証はない。置換先で manager の到達性とユニットの配置・
  `is-enabled` を確認し、必要に応じて再設置、daemon-reload、enable、start を行う。
- UI サーバーは worker の移行確認後に任意で起動する。専用ユニットを採る場合は同じ永続
  チェックアウト・venv を使い、起動コマンドを `python -m backend serve --db "$ADC_DB" --port 8765`
  相当とする。bind は実装どおり localhost（`127.0.0.1`）のみ。外部公開は行わない。

### 監視側の実施記録（雛形）

| 観測項目 | 結果 | 証拠・理由 |
| --- | --- | --- |
| VM、実行日時（UTC）、対象コミット | 実施済み | 監視側 VM、2026-12-10T14:04〜14:05Z、main 7f4b2f8（PR #93 マージ後） |
| systemd バージョン、PID 1、既定ターゲット、system/user バスと操作権限 | 実施済み | systemd 255、PID 1 は systemd、既定ターゲット default.target、SystemState=running。user バスは接続不可（No medium found）。system manager は応答し、監視側に設置・操作権限あり |
| 採用した監督方式、または直接起動 | 成立 | system manager（`/etc/systemd/system/` に検証ユニットを設置）。user manager は BLOCKED（バス接続不可）だが system manager で代替成立 |
| 別 DB と検証リモート、元 tip、起動・異常終了からの再起動・正常停止・journal | 実施済み | adc-state tip 52dba73 をローカル bare リモートへ複製し別 DB へ復元（integrity ok、checkpoint sequence 51）。起動成功、親 SIGKILL 後に RestartSec=10s で再起動（MainPID 102164→102468、NRestarts=1）、journal に記録あり。検証ユニットは停止・撤去済み |
| 停止時の子 PID／PGID、調停・checkpoint、所要時間 | 実施済み | 子 PID/PGID 102705 が RUNNING 中に `systemctl stop`、0.376 秒で親・子とも消滅（残留なし、タイムアウトなし）。タスクは RETRY_WAIT・リース解放、checkpoint sequence 63。明示 stop 後 12 秒待っても再起動なし |
| 代替ジョブ停止、最終 tick run／完了時刻・先端 SHA | 実施済み | 2026-12-11 00:41 JST に代替起動ジョブを無効化。直前の代替起動が dispatch した最終 tick run 48583443977（workflow_dispatch、2026-12-10T15:41:12Z 開始、15:41:32Z 完了、success）を確認し、実行中・保留中の tick は無し。adc-state tip は def64019d2c06acb93b0d670716dcd17d2f2ff56 |
| 復元元 tip、切替前後の組織／タスク状態・checkpoint sequence | 実施済み | main 5b34f95 のチェックアウトと venv を永続領域（`~/.local/share/ai-dev-colony/`）に用意し、`restore-state` で tip def64019 から `~/.local/state/ai-dev-colony/state.sqlite3` へ復元（出力 `state_tip` の一致を確認、tip sidecar 保存済み）。復元直後と worker 起動直後のいずれも integrity ok、組織状態 RUNNING、checkpoint sequence 52、タスク3件（demo-add-double-coverage／new-task／stopped-task）すべて SUCCEEDED・リースなし、イベント52件で一致し連続性を確認。worker は `adc-worker.service`（system manager、`/etc/systemd/system/`）として 2026-12-10T15:42:53Z に起動し ActiveState=active、enable 済み（is-enabled=enabled）。Git の push 認証情報が無いため `--state-remote` は省略し、worker 本体の git 同期は未有効化のまま（公開は下記 API ミラー方式） |
| 旧ジョブ削除、schedule 無効化の有無、競合検知の観測 | 一部実施 | 代替起動ジョブは worker 稼働と状態の連続性を確認後に削除済み。tick schedule の無効化は本人のブラウザ作業のため未実施（任意）。schedule 起動は設置以来一度も発火していない（全 run が workflow_dispatch）。競合検知（worker 本体・ミラーとも）の実地観測は未実施のため `NOT_RUN` |
| adc-state 公開（API ミラー方式） | 実施済み | 専用トークンの安全な登録が入力ページ検証と合わず不成立だったため、本人の承認（2026-12-11 01:19 JST）により運用側ミラーで公開を有効化。監視側スクリプトが DB の整合スナップショット（sqlite3 backup API、integrity ok）を取り、tip sidecar と adc-state 先端の一致を確認したうえで Git Data API（blob→tree→commit→ref 更新、force なし）で公開し、成功後に sidecar を更新する。不一致時は公開せず競合として報告し sidecar は書き換えない（旧 tick schedule 発火の検知も兼ねる）。製品本体の git 同期は未有効化のまま。初回公開は 2026-12-11 01:20 JST、tip def64019→018673ca（checkpoint sequence 52、state.sqlite3 blob a96c1765 で照合一致、親は旧 tip で fast-forward）。2回目実行は変化なしでスキップを確認。以後は1時間ごとの定期ジョブで実行し、失敗・競合時のみ報告する |
| VM 置換後の復旧 | NOT_RUN | |
| AC-07・AC-12 の継続確認 | 実施済み | 停止時の子回収・調停を実 worker で再観測。既存の受入判定（AC-07 PASS）は更新しない |

### ローカル fixture の橋渡しキュー（P11-01）

`live-discover` の既定は全役割 Gemini。既存の live 用ポリシーとローカル DB を指定し、
implementer と reviewer を切り替える例は次のとおり。

```sh
python -m backend live-discover --db "$ADC_DB" --policy "$ADC_LIVE_POLICY" \
  --evidence "$ADC_FIXTURE_EVIDENCE" \
  --implementer-adapter codex-bridge --reviewer-adapter claude-bridge
```

各 `--<role>-adapter` に `gemini` を指定するか、省略するとその役割の橋渡しは無効になる。
キューは DB の隣の `bridge/` に作成される。`--bridge-dir` で上書きできる。
対象は既定シナリオのローカル fixture。橋渡しを使う場合も、統合には検証済みの
コミットと実装・レビュー双方の異なる `session_ref` が必要。

- 実行者は `requests/<request_id>.json` を `claimed/` に原子的に移してから処理する。
  組織の停止・一時停止中と期限切れの依頼は claim しない。
- `base` は `--evidence` で指定した fixture Git 履歴のコミット ID。
  実装は `allowed_paths` の通常ファイルに対する UTF-8 の unified diff を返す。
  diff は最大 16 KiB。
- 結果は一時ファイルを rename して `results/<request_id>.json` に置く。
  `completed_at` はタイムゾーン付き日時、`usage` は
  `{"calls":1,"input_tokens":null,"output_tokens":null,"cost":"unknown"}` の形式。
  エラー時は `status: "error"` と `value: null` を返す。
- `done/` 内の隠しファイルと `result-*.json` はアダプターの再利用・監査用記録。
  依頼や結果、モデル名・セッション識別子には秘密や個人情報を入れない。
