# AI Dev Colony（ADC）

複数の AI が自律的に課題発見・議論・実装・レビュー・統合を継続し、ユーザーは 2D 箱庭 UI でその様子を観察する基盤。

- 設計書：[docs/DESIGN.md](docs/DESIGN.md)
- アーキテクチャ決定：[docs/adr/adr-001-initial-architecture.md](docs/adr/adr-001-initial-architecture.md)
- イベント契約：[docs/EVENT_SCHEMA.md](docs/EVENT_SCHEMA.md)
- 更新と記録の移行：[設定・DB の控えと JSONL](docs/data-compatibility.md)
- 進捗：[docs/progress/STATUS.md](docs/progress/STATUS.md)
- バックログ：[docs/progress/BACKLOG.md](docs/progress/BACKLOG.md)
- 受入基準の状態：[docs/progress/VALIDATION.md](docs/progress/VALIDATION.md)
- 決定ログ：[docs/decision-log.md](docs/decision-log.md)

## Windows への導入（検証版・未公開）

1. 入手元を確認した `AIDevColony-Setup.exe` をダブルクリックします。コード署名がないため、SmartScreen で「Windows によって PC が保護されました」と表示されることがあります。信頼できるファイルだと確認できた場合だけ「詳細情報」→「実行」を選んでください。実行できない場合は保護機能を無効にせず中止してください。
2. 画面に従ってインストールし、スタートメニューまたはデスクトップの「AI Dev Colony」を開きます。管理者権限やターミナルは不要です。既定のブラウザーにこの PC 専用の画面が開きます。初回はデモの箱庭が表示されます。
3. 終わるときは「アプリを終了」を押します。タブだけ閉じた場合はショートカットから再度開けます。

更新はアプリを終了してから新しいセットアップを実行します。削除は Windows の「設定」→「アプリ」から行います。本体は `%LocalAppData%\Programs\AIDevColony`、データは `%LocalAppData%\AIDevColony` に保存し、更新・削除後もデータは残ります。

[初めての方へ（自分のAIで練習するまで）](docs/windows-first-run.md) ・ [検証結果と残件](docs/verification/p13.md) ・ [開発者向けビルド手順](docs/ci/windows-installer.md)

## 開発環境

Python 3.12 でリポジトリのルートから実行する。

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r tests/requirements.txt
python -m pytest
```

初期ポリシーは [backend/policy.toml](backend/policy.toml) にあり、`backend.policy.load_policy()` でバージョンごと読み込める。初期値はデモモード。テストとローカルデモに環境変数は不要。

## 実行許可・予算・停止

信頼側の実行コードは、実行前に `ExecutionControl.reserve()` に tick ID と実際の操作を渡す。tick ID は同じ tick 内の全ワーカーで共有する。ファイル操作には信頼側で選んだ隔離チェックアウトと、操作対象の全パスを指定する。既定の許可範囲はプロジェクト `local-demo`、リポジトリ `local/demo`、ブランチ `main`、パス `fixtures/demo-repo/`。ツールの許可リストはファイルの読み書きと provider 呼び出しを対象とする。実行側は、許可を得た対象へのアクセスを実際の操作時にも強制する。

予約時に同時実行枠、tick 内のタスク数、tick 内および UTC 日単位の provider 呼び出し数を計上する。信頼側は予約した回数と返された tick の期限内で処理し、終了を確認してから `release()` で同時実行枠を解放する。異常終了後の予約も保存されるため、処理の終了を確認した上で解放する。呼び出し回数とタスク数は解放後も計上され、費用は `unknown` と記録される。

運用操作は信頼側の `Coordinator.transition_organization()` で一時停止を `PAUSING → PAUSED`、緊急停止を `STOPPING → STOPPED` と進める。中間状態に入った時点で新規の取得・起動・予約を拒否する。再起動後も状態は SQLite に保持され、明示的に `RUNNING` へ遷移したときに受付を再開する。実行プロセスの終了と回収は、プロセスを所有する実行側が担う。

## ローカルデモ

```sh
python -m backend seed-demo --db ./demo.db --scenario bug
python -m backend tick --db ./demo.db --project local-demo --agent demo-implementer
```

`seed-demo` は SQLite に企画・実装・レビュー担当の mock 個体を登録し、選択した課題を投入する。同じ DB に同じシナリオを再投入しても課題を重複登録しない。`coverage` はテスト例を追加して初回レビューで合格する。`bug` は既知の境界値不具合を修正し、レビューの指摘後に境界値のテスト例を追加する。`max_rework_attempts = 0` のポリシーで `bug` を実行すると初回不合格で `BLOCKED` になる。ポリシーファイルは両コマンドの `--policy` で指定できる。

デモの実装候補はメモリ上で検証し、レビューと統合判定のイベントには同じ候補のダイジェストを記録する。統合判定は SQLite 上のシミュレーションで、外部 AI、Git、CI は呼び出さない。予算は提案時に 1 回分、tick では課題ごとに初回と許可された再作業の実装・レビュー回数分を先に予約する。サマリーとイベントには `mode: demo` が入る。

`tick` はチェックポイントを保存して JSON サマリーを出力する。保存時は終了コード 0（`WAITING` を含む）、実行エラーは 1、引数の誤りは 2。ライブラリからは `backend.tick.tick()` を呼べる。DB ごとに同じ reducer を使用する。既存の事前登録済みタスクは引き続き P1-05 の状態遷移のみで処理する。タスク更新、予算予約、チェックポイントは同時にコミットされるため、中断した場合は次回の tick で再調停する。

## 開発方式

GAD（Muse＝管理、Codex＝実装、Gemini＝独立レビュー、GitHub Actions＝検証）で開発する。ADC 本体は本リポジトリ内に分離して実装し、既存 GAD の資産は変更しない。

### Gemini セッション分離の検証（P2-03）

ローカルで `backend/policy.toml` をコピーし、`mode = "live"` と
`project_allowlist = ["local-live"]` を設定する。Gemini API の認証情報は実行環境の
`GEMINI_API_KEY` から読み込む。

```bash
python -m backend live-sessions --db live-sessions.db --policy /path/to/live-policy.toml
```

固定のローカル fixture を使い、提案・パッチ生成・レビューを一度ずつ実行する。
各ロールは、専用の system instruction を持つ履歴なしの Gemini
`generateContent` コンテキストで動作する。`session_ref` はアプリ側で発行する。

SQLite の `local-live` プロジェクトで、同じ `run_id` の `tool.completed`
イベントを確認する。各イベントには個体 ID、provider、応答を得たモデル、
`session_ref` が記録される。レビューの `input_fields` は `candidate` と
`criteria` で、`input_sha256` はその JSON をキー順に並べて UTF-8 でエンコードした
ダイジェスト。候補パッチの適用・テスト実行・統合は、このコマンドの対象外。

### 目標からの課題発見（P2-05）

ローカルのポリシーをコピーし、`mode = "live"` と
`project_allowlist = ["local-discovery"]` を設定する。`GEMINI_API_KEY` は
live 検証環境で注入する。

```sh
python -m backend live-discover --db discovery.db --policy /path/to/live-policy.toml \
  --evidence ./discovery-evidence --delivery-id local-run-001
```

コマンドは fixture の正しさとテストカバレッジの改善を目標として登録する。
レビュー済みのソースと宣言的なケースから境界値とカバレッジを調べ、各課題を
個別の tick として処理する。ベースライン、候補、統合後のテストは、ローカルの
rootless Docker コンテナで実行する。Docker ソケットは
`${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/docker.sock` と
`/var/run/docker.sock` の順で確認する。使用するデーモンにイメージを事前取得する。

```sh
docker pull python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
```

コンテナには信頼済みの検証スクリプトと正規化済みの fixture だけを標準入力で渡す。
ネットワークを切り、非 root・読み取り専用で実行し、ホストのクローンやソケットは
マウントしない。Docker の確認から検証まで最大 5 秒。rootless Docker や
イメージを利用できない場合は課題を `BLOCKED` にし、
`verification.completed` の `reason` に理由を記録する。

`--evidence` には新規ディレクトリを指定する。そこに作成するローカル Git の
`main` には基準スナップショットと検証・レビューが両方合格したコミットが残る。
`attempt/*` から評価した候補を、SQLite の `local-discovery` のイベントから
課題の根拠、開始、検証結果、レビュー結果、完了とそれらに対応する SHA を確認
できる。サマリーの `correlation_id` で同じ実行のイベントを追跡できる。

再配信では同じ DB、証拠ディレクトリ、`--delivery-id` を指定する。結果が保存
されていればその結果を返す。実行中や異常終了で結果を確定できていない場合は
`waiting`（`delivery_incomplete`）を返す。どちらの場合も Git、Gemini、イベント
追記を再実行しない。`--delivery-id` を省略した起動には新しい ID が割り当てられる。
制限による `waiting` または `stopped` は終了コード 1 を返す。実行をやり直す場合は
既存の証拠と予約状態を確認してから、新しい ID と証拠ディレクトリを指定する。

### 同一 run の再配信検証（P7-02 / AC-05）

マージ後、監視側（Muse）の VM で、上記の live-discover 用ポリシーを使って実行する。
`GEMINI_API_KEY` は環境変数で注入し、`--output` には親ディレクトリが存在する新規パスを指定する。

```sh
python -m scripts.validate_ac05 --policy /path/to/live-policy.toml \
  --output /path/to/new/ac05-evidence
```

初回に全課題の完了、Gemini の利用記録、承認済みの Git 統合を確認してから、同じ引数で
再配信する。採取中は同じ DB と fixture Git に別のプロセスから書き込まない。
`result.json` の `matching` でイベント列（sequence・ID・種別）、ref 名と SHA、
コミット SHA 列、統合イベント、`tool.completed` の provider 利用記録、CLI サマリーの
一致を確認できる。照合元は `before.json` と `after.json`、CLI の結果は
`initial.json` と `redelivery.json` に保存する。

終了コード 0 は全項目一致（`PASS`）、1 は差分あり（`FAIL`）、2 は初回成功や再配信の
確認ができなかった場合（`NOT_RUN`）。監視側は実 API の実行結果と出力ディレクトリを保管し、
[VALIDATION.md](docs/progress/VALIDATION.md#p6-02-の判定根拠) に根拠を記録する。
全項目が一致した実測で AC-05 を `PASS` に更新する。実 API 成功後の再配信まで確認できない
場合は、理由を記録し AC-05 を `NOT_RUN` のままとする。

### 比較実験（P6-04）

比較実験は同じコマンドに `--scenario comparison` を追加して実行する。
新しい証拠ディレクトリを使い、ポリシーで 4 エージェント、同時実行 2 件、
tick 内のタスク 2 件、tick と日次の provider 呼び出し各 15 回分を確保する。
`double` のテストケースについて、正負の整数を使う仮説と、ゼロと非ゼロを使う仮説を、
同じ基準コミットから作成した個別クローンで並行評価する。

`experiment.completed` と `decision.made` は `experiment_group_id` で追跡できる。
信頼側テストと独立レビューに合格した候補の中から、異なる入力のカバレッジ、
変更行数で見た変更リスク、試行時間、試行順の順に比較する。採用候補は既存の
統合後テストを通過すると証拠リポジトリの `main` に残る。評価したコミットは
`experiment/<group>/<hypothesis>` から確認できる。

### P2-06 の証拠採取

P2-06 の証拠採取では、新規 DB と新規証拠ディレクトリを使う。各課題の
tick は、検証・レビューを参照する `integration.completed` と、最終状態を
含む SQLite チェックポイントを記録する。レビュー担当が修正と企画担当への
引き渡しを推薦した場合、再作業枠の範囲で担当変更を記録して実行する。

正常に終了した実行や、再作業上限で止まった実行では、`--evidence` 内の
`evidence.json` に同一相関 ID のイベントとチェックポイント番号を出力する。
実行エラー時は SQLite に記録された途中経過を確認できる。判定方法は
[VALIDATION.md](docs/progress/VALIDATION.md#p2-06-の判定根拠) を参照。

Provider の追加・廃止、CLI の確認済みバージョンと契約テストは [Provider 互換性と追加手順](docs/provider-compatibility.md) を参照。

P11 の隔離 fixture で Codex とマルを使う手順は [ブリッジ監視の運用手順](docs/operations/bridge-monitor.md) を参照。

## 箱庭 UI

Python の依存関係をセットアップした後、Node.js 22.12 以降でフロントエンドをビルドする。

```sh
npm --prefix frontend ci
npm --prefix frontend run build
python -m backend seed-demo --db ./demo.db --scenario bug
python -m backend serve --db ./demo.db --port 8765
```

ブラウザーで `http://127.0.0.1:8765/` を開く。FastAPI がビルド済みの画面と API を同じオリジンで配信する。
開発時は API サーバーを起動したまま `npm --prefix frontend run dev` を実行する。
Vite のプロキシ先を変更するには `ADC_API_ORIGIN` を指定する。

箱庭 UI のブラウザーテストは、一時 SQLite DB に記録済みイベントを用意して読み取り API を起動する。
バックエンドの依存関係をインストールした Python 環境を有効にして実行する。

```sh
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend test
```

既存の Chromium を使う場合は `ADC_CHROMIUM` に実行ファイルのパスを指定する。
別の Python を使う場合は `ADC_PYTHON` に実行ファイルのパスを指定する。

## 関連

このリポジトリの開発過程の記録と、実際に使っているIssue・設計書のテンプレートをnoteにまとめています（有料・無料部分あり）。興味があればどうぞ。
https://note.com/gakushiru_2026/n/n288d55048378
