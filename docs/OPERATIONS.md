# ADC 運用手順

方式 A は、1 回の起動で有限の tick を実行し、SQLite を `adc-state` に保存する。
UI は観察用。起動・停止・再開は権限を持つ運用者が行う。
設計根拠は [設計書 §9.2](DESIGN.md#92-adcの稼働方式) と
[ADR-002](adr/adr-002-persistent-store.md) を参照。

## 起動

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

## 停止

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

## 再開

1. 停止理由が解消したこと、前回ジョブが終了したこと、リモートの先端と保留タスクを確認する。予算枯渇・認証障害・重大なポリシー違反では原因を解消するまで運転を保留する。
2. 権限を持つ運用者が上のコマンド末尾の引数を `resume` に変更して実行する。`system.resumed` と `to=RUNNING` が保存されたことを確認する。`BUDGET_EXHAUSTED` や `DEGRADED` からの直接再開は拒否されるため、障害の回復を先に行う。
3. Actions を無効化していた場合は有効化し、手動または定期起動を 1 回確認する。設置前はローカルの起動コマンドを使う。保存済み sequence の続きから進み、適格な課題があれば取得することを確認する。

## 障害時の対応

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
従来の tick と代替起動ジョブの切替は P8-05 で行う。切替前の検証には
別 DB とテスト用の bare Git リポジトリを使う。

### 復元と起動

1. 障害復旧では監視側で worker とローカル DB の書き込みを停止し、
   残っている DB、WAL、SHM、`.adc-state-tip` を保全する。
   初回移行では P8-05 の手順で最後の tick の完了を確認する。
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
4. Git のコミット用 identity とリモートへの書き込み権限を用意し、復元コマンドが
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
