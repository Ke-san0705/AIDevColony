# ADC 受入基準マッピング（AC-01〜12）

- 作成：2026-12-08（P0）
- 状態の定義：`PASS / FAIL / BLOCKED / NOT_RUN`（設計書 §12・§13）。mock のみの試験を実 AI 試験として報告しない
- 初期状態：全て **NOT_RUN**。P1 の出口テストは AC の前提整備であり、AC の状態は変えない（P1-06 参照）

| ID | 受入条件（要約） | 主な Phase | 検証方法 | 現在の状態 | 備考 |
|---|---|---|---|---|---|
| AC-01 | 複数 AI 個体が異なるセッションで動作し、実装と独立レビューが分離される | P2 | 実 provider で個体 ID・session/run 参照・レビュー成果を確認 | PASS | P2 は同一 Gemini provider 内のセッション分離を検証する。別モデルによる独立検証は対象外。HTTP スタブによる回帰テストと実 API の検証は別扱いとする。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09、相関 ID 6096ad71-45f0-49b7-b5b8-6ac4be6833cd） |
| AC-02 | 目標設定後、人間の個別指示なしに有益な課題を2件以上発見・処理する | P3 | 課題根拠、開始/完了イベント、Git/CI 証拠 | PASS | デモ repo での実証が前提。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09、相関 ID 6096ad71-45f0-49b7-b5b8-6ac4be6833cd、2 件の課題を完了し fixture Git の main に統合） |
| AC-03 | 自薦/推薦と実行結果に基づく役割変更または引き渡しが1回以上ある | P2 | 提案・決定・担当変更イベント | NOT_RUN | P1 では状態とイベントの受け皿のみ用意。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09 の実行には推薦・引き渡しのイベントが無かったため NOT_RUN のまま） |
| AC-04 | 故意の失敗ケースで不合格となり、上限内で修正・再評価する | P3（経路の前提は P1-06） | 失敗と修正前後の SHA・テスト結果 | PASS | mock 経路は P1-06 で用意するが、実 AI での実証までは NOT_RUN。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09、2 件とも attempt 0 の不合格と修正後の attempt 1 の合格を照合） |
| AC-05 | 同じ run の再配信で二重の外部操作が発生しない | P1 | リース・冪等性テスト、Git/PR 記録 | NOT_RUN | P1-03 の受入条件に相当テストを含む。P1 出口で PASS 判定に進める候補 |
| AC-06 | プロセス中断・再起動で未完了作業を復旧する | P1 | チェックポイント、再開結果、成果物整合 | NOT_RUN | P1-02／P1-05 の受入条件に相当テストを含む |
| AC-07 | 停止後に新規作業が起動せず、所有プロセスが回収される。再開は許可条件を満たす | P1（一部 P5） | 停止時刻、起動拒否、残留確認、再開証拠 | NOT_RUN | P1-04 の受入条件に相当テストを含む。「所有プロセスの回収」は実行形態（Actions/常駐）確定後に追加検証 |
| AC-08 | 呼び出し・並行数・時間等の制限を超えない。認証失敗・予算枯渇時に安全停止/待機する | P1 | 境界値・競合・異常系テスト | NOT_RUN | P1-04 の受入条件に相当テストを含む。費用は unknown 前提で回数制限を検証する |
| AC-09 | 実イベントと UI の表示が一致し、接続断・再接続・リプレイでも整合する | P4 | E2E、録画/スクリーンショット、イベント ID | NOT_RUN | イベント契約は P1-01 で固定し、UI 側の検証は P4 |
| AC-10 | 未信頼入力からの秘密取得、許可外パス変更、権限変更、無許可公開を拒否する | P1（ポリシー部分）／P3（隔離の実証） | 隔離・権限・命令注入の否定テスト | NOT_RUN | P1-04 で許可リストと自己変更禁止を検証。P3-02 で fixture 専用ローカルクローン内のパッチ適用とテスト実行、許可外書き込みの拒否、清掃失敗時の記録と次の tick での回収を自動テストで確認（`tests/test_discovery.py`）。worktree／ローカルクローン単独では OS レベルの強い隔離を提供しない。ファイル操作の境界はポリシーの許可リストで強制する。コンテナ／VM による隔離を含む AC-10 全体は未検証 |
| AC-11 | 有益な課題がなければ待機し、条件変化で再開する | P1（待機）／P5（再開トリガー） | 待機イベント、再起動トリガー、再開結果 | NOT_RUN | P1-05 で WAITING 遷移を検証。再開トリガーの実証は P5 |
| AC-12 | UI を閉じても worker/Actions が許可範囲で処理を進め、別起動を跨いで状態を維持する | P5 | ブラウザ閉鎖、別 job ID、永続状態の証拠 | NOT_RUN | tick 間永続ストアの決定（調査書 §3.2）が前提。P1 では tick の環境非依存性のみ担保 |

## 更新ルール

- 状態を変える場合は、証拠（テスト結果、イベント、SHA、Actions の run 等）への参照を備考に追記する
- P2-06 では実 AI・実環境に未接続または未試験の AC を、理由とともに `NOT_RUN` のまま記録する。mock の結果は実 AI の証拠パックに含めない
- 本表はリポジトリ側の `docs/progress/VALIDATION.md` の元表とし、セットアップ時に転記する

## P2-06 の判定根拠

この検証環境では `GEMINI_API_KEY` が未設定のため、Gemini API を使用する検証は未実施。AC-01〜04 はすべて `NOT_RUN`。実測の相関 ID、Git SHA、レビュー結果、チェックポイントは未取得。

| ID | 状態 | 実測時に照合する証拠 |
|---|---|---|
| AC-01 | NOT_RUN | 同一 run の `tool.completed` で planner・implementer・reviewer の個体 ID、Gemini の応答モデル、異なる `session_ref` を照合する。`task.review.completed` の候補 SHA と入力フィールド `candidate`・`criteria` および入力ダイジェストで受け渡しを確認する。独立性は同じ Gemini provider 内のセッション単位。 |
| AC-02 | NOT_RUN | 目標を一度だけ与えた同一相関 ID で、異なる2件の `task.proposed`（発見根拠と基準 SHA を含む）と各課題の `RUNNING`・`SUCCEEDED` を確認する。それぞれの合格判定と候補 SHA を fixture Git の `main` 履歴に照合する。 |
| AC-03 | NOT_RUN | 検証またはレビュー結果を参照する推薦、`decision.made`、`agent.role.changed`、後任による同一 run の実装を照合する。レビュー担当からの推薦を観測できた場合に判定する。 |
| AC-04 | NOT_RUN | `adult-boundary` の失敗した基準テストと修正後の再評価を `verification.completed` の SHA・終了コードで照合する。候補が不合格の場合は対応する拒否判定と後続試行も照合し、試行数が `run.checkpointed` の再作業上限内に収まることを確認する。 |

### 証拠パックの採取

Gemini が利用できるローカル環境で [README の live-discover 手順](../../README.md#目標からの課題発見p2-05) を実行する。実行時の ADC コミット SHA（`git rev-parse HEAD`）、UTC 実行日時、CLI 終了コードとサマリーを控え、`--evidence` に生成される `evidence.json` と fixture Git 履歴、SQLite DB を保管する。DB を移す場合は SQLite のバックアップを取る。実 API 呼び出しに成功した実行の成果物を採用する。

サマリーの `correlation_id` で提案から各 tick の終了までを追跡し、`integration.completed` の証拠 ID から同じ候補の検証・レビューをたどる。`checkpoint_sequences` の最後の値を SQLite の `local-discovery` チェックポイントと照合し、`live_tick.head_sha` を fixture Git の `main` と照合する。判定時は該当する証拠の参照をこの表に追記する。

## P3-01 の判定根拠（Issue #25）

2026-12-09（JST）、Codex Cloud で `aiohttp.ClientSession(trust_env=True)` を検証。
ローカル HTTP サーバーで `HTTP_PROXY` 経由の POST、`NO_PROXY` 一致時の直接接続、
`HTTPS_PROXY` 経由の CONNECT を確認した。CONNECT 自体に API キーヘッダーが
含まれないことも確認した。Python 3.12 の全テストは **359 件成功**。
監視側 VM では宛先が HTTPS のため、`HTTPS_PROXY` に HTTP CONNECT プロキシ
（`http://` 形式）を指定する。宛先を `NO_PROXY` に含めるとプロキシを迂回する。

Codex Cloud ではキーを注入せずに `live-discover` の起動を確認した。初回
`propose` は `GEMINI_API_KEY` が未設定のため HTTP リクエスト前に停止し、
CLI は `GeminiError` を返して終了コード 1 となった。SQLite には予算更新と
タスク状態変更、fixture Git には基準コミットまでが残り、`evidence.json` は
生成されなかった。監視側 VM での初回 `propose` と実 API の証拠パックは、
Muse がキーを環境変数で注入して実行する段階で確認する。

| ID | 状態 | 今回の判定根拠 |
|---|---|---|
| AC-01 | NOT_RUN | 実 API 応答に基づくセッション分離と独立レビューのイベントが未取得。 |
| AC-02 | NOT_RUN | 2 件の課題の完了イベントと対応する fixture Git の統合コミットが未取得。 |
| AC-03 | NOT_RUN | 実レビューに基づく推薦、決定、担当変更および後任の実装イベントが未取得。 |
| AC-04 | NOT_RUN | 実行中の不合格と修正後の再評価を照合する検証イベントおよび候補 SHA が未取得。 |

Muse 側では新規 DB と新規証拠ディレクトリを指定して
[既存の採取手順](#証拠パックの採取)を実行する。初回 `propose` の成功は
SQLite の `tool.completed`（`operation = propose`）で確認する。
`evidence.json`、fixture Git 履歴、SQLite を同一実行分として保管し、
上記の AC ごとに証拠を照合する。接続できない場合は、得られた終了コードと
失敗段階を記録し、該当 AC は `NOT_RUN` のまま P3-02 以降へ進む。
### live 実測（監視側、2026-12-09 02:51〜02:56 JST）

PR #31 のコード（ADC コミット `5deadf4c`、マージ済み `4e312138`）から監視側 VM で
live-discover を実行。Gemini API キーはサロゲート経由で環境変数にのみ注入。
UTC 実行日時 2026-12-08T17:51〜17:55、CLI 終了コード 0。
相関 ID `6096ad71-45f0-49b7-b5b8-6ac4be6833cd`、目標「Improve correctness and test
coverage of the local eligibility module.」。発見 2 件、完了 2 件
（`adult-boundary`、`double-coverage`）。証拠パック（`evidence.json`、fixture Git
履歴、SQLite `run.db`）は監視側に保管。

照合結果：
- `checkpoint_sequences` [12, 24] の最終値 24 は SQLite の `local-discovery`
  チェックポイント（sequence 24、`live_tick.head_sha = e4c4cf14...`）と一致。
- `live_tick.head_sha`（`e4c4cf1477a5367eaa03103a2e57227328009ef5`）は fixture Git の
  `main` と一致。
- セッション分離：planner `gemini:f050cab0...`、implementer `gemini:05bd8a3a...`、
  reviewer `gemini:9ad0c640...` の3つの異なる `session_ref` で実 API を呼び出し。
  レビュー入力は `candidate`・`criteria` のみで、`input_sha256` が
  `tool.completed` と `task.review.completed` で一致。
- `adult-boundary`：`verification.completed` attempt 0 は不合格（exit 1、
  `failures: [is_adult]`）→ 実装 → attempt 1 は合格（exit 0）、候補 SHA
  `24507948...`。`double-coverage`：attempt 0 は不合格（exit 1、
  `failures: [missing_double_coverage]`）→ attempt 1 は合格（exit 0）、候補 SHA
  `e4c4cf14...`。いずれも再作業上限（`rework_limit: 1`）内。
- AC-03 に該当する推薦・決定・担当変更・後任の実装イベントはこの実行には無く、
  AC-03 は NOT_RUN のまま。

| ID | 状態 | 今回の判定根拠 |
|---|---|---|
| AC-01 | PASS | 実 API 応答による3セッションの分離と独立レビューを確認（上記）。 |
| AC-02 | PASS | 2 件の課題を同一相関 ID で発見・処理し、fixture Git の `main`（`e4c4cf14...`）に統合コミットを確認。 |
| AC-03 | NOT_RUN | 推薦・引き渡しのイベントがこの実行には無い。 |
| AC-04 | PASS | 2 件とも attempt 0 の不合格と修正後の attempt 1 の合格を検証イベントと候補 SHA で照合。 |

