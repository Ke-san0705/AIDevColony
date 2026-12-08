# AI Dev Colony（ADC）

複数の AI が自律的に課題発見・議論・実装・レビュー・統合を継続し、ユーザーは 2D 箱庭 UI でその様子を観察する基盤。

- 設計書：[docs/DESIGN.md](docs/DESIGN.md)
- アーキテクチャ決定：[docs/adr/adr-001-initial-architecture.md](docs/adr/adr-001-initial-architecture.md)
- イベント契約：[docs/EVENT_SCHEMA.md](docs/EVENT_SCHEMA.md)
- 進捗：[docs/progress/STATUS.md](docs/progress/STATUS.md)
- バックログ：[docs/progress/BACKLOG.md](docs/progress/BACKLOG.md)
- 受入基準の状態：[docs/progress/VALIDATION.md](docs/progress/VALIDATION.md)
- 決定ログ：[docs/decision-log.md](docs/decision-log.md)

## 開発環境

Python 3.12 でリポジトリのルートから実行する。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r tests/requirements.txt
python -m pytest
```

初期ポリシーは [backend/policy.toml](backend/policy.toml) にあり、`backend.policy.load_policy()` でバージョンごと読み込める。初期値はデモモード。P1-01 の検証に環境変数は不要で、実行核の起動手順は後続タスクで追記する。

## 実行許可・予算・停止

信頼側の実行コードは、実行前に `ExecutionControl.reserve()` に tick ID と実際の操作を渡す。tick ID は同じ tick 内の全ワーカーで共有する。ファイル操作には信頼側で選んだ隔離チェックアウトと、操作対象の全パスを指定する。既定の許可範囲はプロジェクト `local-demo`、リポジトリ `local/demo`、ブランチ `main`、パス `fixtures/demo-repo/`。ツールの許可リストはファイルの読み書きと provider 呼び出しを対象とする。実行側は、許可を得た対象へのアクセスを実際の操作時にも強制する。

予約時に同時実行枠、tick 内のタスク数、tick 内および UTC 日単位の provider 呼び出し数を計上する。信頼側は予約した回数と返された tick の期限内で処理し、終了を確認してから `release()` で同時実行枠を解放する。異常終了後の予約も保存されるため、処理の終了を確認した上で解放する。呼び出し回数とタスク数は解放後も計上され、費用は `unknown` と記録される。

運用操作は信頼側の `Coordinator.transition_organization()` で一時停止を `PAUSING → PAUSED`、緊急停止を `STOPPING → STOPPED` と進める。中間状態に入った時点で新規の取得・起動・予約を拒否する。再起動後も状態は SQLite に保持され、明示的に `RUNNING` へ遷移したときに受付を再開する。実行プロセスの終了と回収は、プロセスを所有する実行側が担う。

## ローカル tick（P1-05）

```sh
python -m backend tick --db ./demo.db --project local-demo --agent worker
```

対象の SQLite DB にプロジェクトと `provider=mock` のエージェントを事前登録する。既定ポリシーを使う場合はリポジトリを `local/demo`、既定ブランチを `main` とし、タスクを処理できるよう組織を `RUNNING` にする。独自の信頼済みポリシーは `--policy` で指定できる。

1 回の tick が JSON サマリーを出力する。チェックポイントの保存に成功すると終了コード 0（候補なしの `WAITING` を含む）、設定や DB などにエラーがあれば 1、引数の誤りは 2。ライブラリからは `backend.tick.tick()` を呼べる。CLI は `backend.tick.reduce_tick` を使って直近の tick サマリーを投影する。DB ごとに同じイベント reducer を使う。

処理は SQLite 内のデモ用状態遷移で、外部の AI 呼び出しやリポジトリ操作は発生しない。模擬実行 1 件につき provider 呼び出し枠を 1 件計上する。タスク更新、予算予約、チェックポイントは同時にコミットされる。途中でプロセスが終了した場合は次回の tick で再調停する。

## 開発方式

GAD（Muse＝管理、Codex＝実装、Gemini＝独立レビュー、GitHub Actions＝検証）で開発する。ADC 本体は本リポジトリ内に分離して実装し、既存 GAD の資産は変更しない。
