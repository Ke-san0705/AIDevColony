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
