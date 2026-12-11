# ADC 受入基準マッピング（AC-01〜12）

- 作成：2026-12-08（P0）
- 状態の定義：`PASS / FAIL / BLOCKED / NOT_RUN`（設計書 §12・§13）。mock のみの試験を実 AI 試験として報告しない
- 初期状態：全て **NOT_RUN**。P1 の出口テストは AC の前提整備であり、AC の状態は変えない（P1-06 参照）

[P7 出口の判定根拠](#p7-05-の判定根拠issue-76)・[証拠パック](evidence/p7-05/README.md)

| ID | 受入条件（要約） | 主な Phase | 検証方法 | 現在の状態 | 備考 |
|---|---|---|---|---|---|
| AC-01 | 複数 AI 個体が異なるセッションで動作し、実装と独立レビューが分離される | P2 | 実 provider で個体 ID・session/run 参照・レビュー成果を確認 | PASS | P2 は同一 Gemini provider 内のセッション分離を検証する。別モデルによる独立検証は対象外。HTTP スタブによる回帰テストと実 API の検証は別扱いとする。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09、相関 ID 6096ad71-45f0-49b7-b5b8-6ac4be6833cd） |
| AC-02 | 目標設定後、人間の個別指示なしに有益な課題を2件以上発見・処理する | P3 | 課題根拠、開始/完了イベント、Git/CI 証拠 | PASS | デモ repo での実証が前提。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09、相関 ID 6096ad71-45f0-49b7-b5b8-6ac4be6833cd、2 件の課題を完了し fixture Git の main に統合） [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で 2 件を完了。 |
| AC-03 | 自薦/推薦と実行結果に基づく役割変更または引き渡しが1回以上ある | P2 | 提案・決定・担当変更イベント | PASS | P1 では状態とイベントの受け皿のみ用意。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09 の実行には推薦・引き渡しのイベントが無かったため NOT_RUN のまま） ／[P6-01 の判定根拠](#p6-01-の判定根拠) [P6-06](#p6-06-の判定根拠issue-66) ／[P7-01 の判定根拠](#p7-01-の判定根拠issue-72)（2026-12-09、監視側 live 実測で同一相関 ID の推薦→決定→担当変更→後任の実装イベント列を確認） |
| AC-04 | 故意の失敗ケースで不合格となり、上限内で修正・再評価する | P3（経路の前提は P1-06） | 失敗と修正前後の SHA・テスト結果 | PASS | mock 経路は P1-06 で用意するが、実 AI での実証までは NOT_RUN。[P2-06 の判定根拠](#p2-06-の判定根拠)／[P3-01 の live 実測](#p3-01-の判定根拠)（2026-12-09、2 件とも attempt 0 の不合格と修正後の attempt 1 の合格を照合） [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で両課題の基準不合格と修正後の合格を確認。 |
| AC-05 | 同じ run の再配信で二重の外部操作が発生しない | P1 | リース・冪等性テスト、Git/PR 記録 | PASS | [P6-02 の判定根拠](#p6-02-の判定根拠)／[P5-05 の判定根拠](#p5-05-の判定根拠issue-53) [P5-06 証拠パック](evidence/p5-06/README.md#ac-の判定根拠) [P6-06](#p6-06-の判定根拠issue-66) ／[P7-02 の判定根拠](#p7-02-の判定根拠issue-73)（2026-12-09、監視側 live 実測で実 Gemini API 成功後の同一 run 再配信前後でイベント列・Git ref・コミット列・統合・provider 利用記録・サマリーがすべて一致） |
| AC-06 | プロセス中断・再起動で未完了作業を復旧する | P1 | チェックポイント、再開結果、成果物整合 | PASS | ローカルの独立ワーカーで期限切れリースの回収、再実行、Git 成果物の整合を確認。[P5-03 の判定根拠](#p5-03-の判定根拠issue-51) [P5-06 証拠パック](evidence/p5-06/README.md#ac-の判定根拠) |
| AC-07 | 停止後に新規作業が起動せず、所有プロセスが回収される。再開は許可条件を満たす | P1／P5／P8 | 停止時刻、起動拒否、残留確認、再開証拠 | PASS | 監視側 VM の P8-03 実証で、製品の実経路による所有プロセス回収、停止中の新規取得の抑止、明示再開後の完了を確認。[P8-06 の判定根拠](#p8-06-の判定根拠issue-88)・[P8 出口の証拠パック](evidence/p8-06/README.md) |
| AC-08 | 呼び出し・並行数・時間等の制限を超えない。認証失敗・予算枯渇時に安全停止/待機する | P1 | 境界値・競合・異常系テスト | PASS | ローカルの live CLI で呼び出し数・並行枠・期限の超過時の待機、実行中の期限切れと認証情報欠落時の停止を確認。費用は `unknown`。[P5-05 の判定根拠](#p5-05-の判定根拠issue-53) [P5-06 証拠パック](evidence/p5-06/README.md#ac-の判定根拠) |
| AC-09 | 実イベントと UI の表示が一致し、接続断・再接続・リプレイでも整合する | P4 | E2E、録画/スクリーンショット、イベント ID | PASS | DEMO と live の両方で E2E が成功。live は P3-06 の記録済み live-discover SQLite（相関 ID c5d6d50a-de09-48eb-a0fb-e9eab85c69e5）で実施。[P4-06 の判定根拠](#p4-06-の判定根拠issue-42) |
| AC-10 | 未信頼入力からの秘密取得、許可外パス変更、権限変更、無許可公開を拒否する | P1／P3／P6／P7 | 隔離・権限・命令注入の否定テスト | PASS | Codex Cloud の実 rootless Docker を使う製品経路で、未信頼入力の拒否、候補検証と統合判定、副作用なし、隔離が使えない場合の BLOCKED を確認。[Issue #81 の判定根拠](#issue-81-の判定根拠ac-10) |
| AC-11 | 有益な課題がなければ待機し、条件変化で再開する | P1（待機）／P5（再開トリガー） | 待機イベント、再起動トリガー、再開結果 | PASS | 実 Actions の別 job で空キューの待機（run 48475643305、checkpoint 24）と、課題投入後の再開・完了（run 48492957489、checkpoint 34）を確認（2026-12-10）。[P5-04 の判定根拠](#p5-04-の判定根拠issue-52) [P5-06 証拠パック](evidence/p5-06/README.md#ac-の判定根拠) [P6-06](#p6-06-の判定根拠issue-66) [P7-04 再開の判定根拠](#p7-04-再開の判定根拠issue-752026-12-10) [証拠パック](evidence/p7-04-actions/README.md) |
| AC-12 | UI を閉じても worker/Actions が許可範囲で処理を進め、別起動を跨いで状態を維持する | P5 | ブラウザ閉鎖、別 job ID、永続状態の証拠 | PASS | UI を起動せず、実 Actions の別 job 4 件を跨いで `adc-state` による状態維持と checkpoint の単調進行（24→34→38→47）を確認（2026-12-10）。[P5-03 の判定根拠](#p5-03-の判定根拠issue-51) [P5-06 証拠パック](evidence/p5-06/README.md#ac-の判定根拠) [P6-06](#p6-06-の判定根拠issue-66) [P7-04 再開の判定根拠](#p7-04-再開の判定根拠issue-752026-12-10) [証拠パック](evidence/p7-04-actions/README.md) |

## 更新ルール

- 状態を変える場合は、証拠（テスト結果、イベント、SHA、Actions の run 等）への参照を備考に追記する
- P2-06 では実 AI・実環境に未接続または未試験の AC を、理由とともに `NOT_RUN` のまま記録する。mock の結果は実 AI の証拠パックに含めない
- 本表はリポジトリ側の `docs/progress/VALIDATION.md` の元表とし、セットアップ時に転記する

## P2-06 の判定根拠

この検証環境では `GEMINI_API_KEY` が未設定のため、Gemini API を使用する検証は未実施。AC-01〜04 はすべて `NOT_RUN`。実測の相関 ID、Git SHA、レビュー結果、チェックポイントは未取得。

| ID | 状態 | 実測時に照合する証拠 |
|---|---|---|
| AC-01 | NOT_RUN | 同一 run の `tool.completed` で planner・implementer・reviewer の個体 ID、Gemini の応答モデル、異なる `session_ref` を照合する。`task.review.completed` の候補 SHA と入力フィールド `candidate`・`criteria` および入力ダイジェストで受け渡しを確認する。独立性は同じ Gemini provider 内のセッション単位。 |
| AC-02 | NOT_RUN | 目標を一度だけ与えた同一相関 ID で、異なる2件の `task.proposed`（発見根拠と基準 SHA を含む）と各課題の `RUNNING`・`SUCCEEDED` を確認する。それぞれの合格判定と候補 SHA を fixture Git の `main` 履歴に照合する。 [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で 2 件を完了。 |
| AC-03 | NOT_RUN | 検証またはレビュー結果を参照する推薦、`decision.made`、`agent.role.changed`、後任による同一 run の実装を照合する。レビュー担当からの推薦を観測できた場合に判定する。 |
| AC-04 | NOT_RUN | `adult-boundary` の失敗した基準テストと修正後の再評価を `verification.completed` の SHA・終了コードで照合する。候補が不合格の場合は対応する拒否判定と後続試行も照合し、試行数が `run.checkpointed` の再作業上限内に収まることを確認する。 [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で両課題の基準不合格と修正後の合格を確認。 |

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
| AC-02 | NOT_RUN | 2 件の課題の完了イベントと対応する fixture Git の統合コミットが未取得。 [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で 2 件を完了。 |
| AC-03 | NOT_RUN | 実レビューに基づく推薦、決定、担当変更および後任の実装イベントが未取得。 |
| AC-04 | NOT_RUN | 実行中の不合格と修正後の再評価を照合する検証イベントおよび候補 SHA が未取得。 [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で両課題の基準不合格と修正後の合格を確認。 |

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
| AC-02 | PASS | 2 件の課題を同一相関 ID で発見・処理し、fixture Git の `main`（`e4c4cf14...`）に統合コミットを確認。 [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で 2 件を完了。 |
| AC-03 | NOT_RUN | 推薦・引き渡しのイベントがこの実行には無い。 |
| AC-04 | PASS | 2 件とも attempt 0 の不合格と修正後の attempt 1 の合格を検証イベントと候補 SHA で照合。 [P3-06 の判定根拠](#p3-06-の判定根拠issue-30)。マージ後の live 実測で両課題の基準不合格と修正後の合格を確認。 |

## P3-06 の判定根拠（Issue #30）

監視側 VM で ADC コミット `e228cb5fd0d9139a8df89e9e84654cc149f4dd13`
（Issue #29 の [PR #35](https://github.com/Ke-san0705/AIDevColony/pull/35) の
マージ `ab7f2487` を含む）を使い、以下を実行した。

```sh
python -m backend live-discover --db run.db --policy live-policy.toml --evidence evidence
```

終了コードは 0。相関 ID は `c5d6d50a-de09-48eb-a0fb-e9eab85c69e5`、
イベントは 26 件。チェックポイントの sequence `[13, 26]` は SQLite と一致し、
最終チェックポイントの `live_tick.head_sha` は fixture Git の `main`
`eb44e4b38a121a4f573182f3497719ad0445e48c` と一致した。
基準コミットは `e3dc2d9`（Snapshot discovery fixture）。
証拠一式（`run.db`、`evidence.json`、fixture Git 履歴）は監視側に保管。
以下は監視側から共有された live 実 API の照合結果に基づく。

| 課題 | 発見根拠と基準検証（attempt 0） | 修正後の候補検証と Git 統合（attempt 1） |
|---|---|---|
| `adult-boundary` | 成人判定の境界ケースが不合格（exit 1、`is_adult`、基準 SHA `e3dc2d9`）。 | 合格（exit 0）。`integration.completed` に対応する `main` のコミットは `cd92b7c2…`。 |
| `double-coverage` | `double` のテストカバレッジが欠落（exit 1、`missing_double_coverage`、基準 SHA `cd92b7c2…`）。 | 合格（exit 0）。`integration.completed` に対応する `main` のコミットは `eb44e4b3…`。 |

両課題の開始・完了は、同一相関 ID の各 task ID に対応する
`task.state.changed`（`RUNNING`／`SUCCEEDED`）で追跡できる。
`gemini-3.5-flash` の実 API 呼び出しには 3 つの異なる `session_ref` を使用した。
`tool.completed`（`review`）と `task.review.completed` の `input_sha256` は
両課題で一致した（それぞれ `28bdebe8…`、`fbab718f…`）。

| ID | 判定 | 根拠 |
|---|---|---|
| AC-02 | PASS | 1 つの目標から 2 件を発見・完了。開始・完了のイベントを同一相関 ID で追跡でき、両課題の統合イベントと fixture Git の `main` のコミットが対応する。 |
| AC-04 | PASS | 両課題で意図的に用意した基準検証が失敗し、修正後の候補 SHA で再評価が合格した。いずれも `rework_limit: 1` の範囲内。 |
| AC-05 | NOT_RUN | 同一 run の再配信は未実施。判定には再配信前後の外部呼び出し記録、統合イベント、Git ref・コミット列の比較が必要。 |
| AC-10（隔離部分） | 一部確認（AC 全体は NOT_RUN） | 実行コード上、両候補の合格は fixture 専用ローカルクローンでのパッチ適用・信頼側テストを経る。共有結果でこの経路の通過を確認した。許可外書き込みの拒否と残留クローンの有無は今回未確認。コンテナ／VM による強い隔離は P3 の対象外。 |

推薦・決定・担当変更に該当するイベントは今回も観測されず、AC-03 は
`NOT_RUN` を維持する。

[提案 CI ワークフロー](../ci/pytest.yml) と同じ `python -m pytest` を
Python 3.12.14 でローカル実行し、372 件が成功した。
この結果は ADC の品質確認として記録し、上記の live 証拠は監視側実測を参照する。

## P4-06 の判定根拠（Issue #42）

2026-12-09（JST）、`origin/main` の `f1e5f2b` を基点とした Issue #42 の変更を
Codex Cloud で検証。Python の全テスト 407 件、フロントエンドのビルド、
既存の Playwright 3 件、AC-09 の DEMO 用 Playwright 1 件が成功した。

### DEMO 表示の検証

`seed-demo --scenario bug` で作成した SQLite を製品の HTTP API とブラウザーで観察し、
SSE 接続を切断した状態で `tick` を実行した。DEMO は製品のデモ経路であり、
以下の画面・イベント ID は DEMO 表示の判定に使用した。live の判定資料は
実 API を使った `live-discover` の保存済みログから採取する。

| 照合項目 | 記録と画面 |
| --- | --- |
| DEMO 識別・切断 | ヘッダーとマップに DEMO を表示。カーソル 7 で「接続切断」「状態未確認」を表示し、最終同期時刻を保持。[切断時の画面](evidence/ac09-demo/disconnected.png) |
| 欠落補完・部屋・状態・証拠 | 復帰後に `after=7` から 32 件を補完し、カーソル 39 までの 39 件を ID と順序で全件照合。レビューイベント `1046a8ce-ad50-4f8b-93ce-ff04a1647449` が検証室の根拠、チェックポイント `b50ca330-0421-4ef6-b08b-ff313c0ba0e3` が WAITING の根拠。タスクの SUCCEEDED と検証成功を `024ed275-e547-4e5d-8c35-ce13ca12dc10` と `b085b38b-d7c0-4a4a-81cc-fb9c685c75e1` で照合。[再接続後の画面](evidence/ac09-demo/reconnected.png) |
| 会話・リプレイ | ページ再読み込み後、発言 `4f149d96-48b5-4221-97a3-334bd9814150` の位置で会議室・記録された意図・根拠 ID を照合。最終カーソルで再接続後と同じ Canvas ピクセル、部屋、状態、会話、証拠、時系列を確認。UI からの書き込みは 0 件。[会話時点](evidence/ac09-demo/replay-meeting.png)・[最終カーソル](evidence/ac09-demo/replay.png) |

[照合したイベント ID 一覧](evidence/ac09-demo/event-ids.json)

### live の検証と AC-09 判定

**PASS**。2026-12-09 10:52〜10:53 JST、監視側 VM で PR #48 の head（`f193934`）から
`ADC_LIVE_DB` に P3-06 の live-discover SQLite のコピーを指定して
`npm run test:ac09` を実行し、AC-09 の live テスト 1 件が成功した。
入力は P3-06 の live 実測の SQLite（2026-12-09 08:56〜08:57 JST の実 API 実行、
相関 ID `c5d6d50a-de09-48eb-a0fb-e9eab85c69e5`、イベント 26 件、
`checkpoint_sequences` [13, 26]。来歴は [P3-06 の判定根拠](#p3-06-の判定根拠issue-30) を参照）。
テストは入力 DB を読み取り専用で開き、イベントを一時 DB へ複製して検証する。
Gemini API キーは不要。

| 照合項目 | 記録と画面 |
| --- | --- |
| LIVE 識別・切断 | ヘッダーとマップに LIVE を表示し DEMO 表示なし。カーソル 13 で「接続切断」「状態未確認」を表示し、最終同期時刻を保持。[切断時の画面](evidence/ac09-live/disconnected.png) |
| 欠落補完・部屋・状態・証拠 | 切断中に後半 13 件を追加し、復帰後に `after=13` から 13 件を補完してカーソル 26 までの 26 件を ID と順序で全件照合。レビューイベント `fccab03a-2250-48f7-9c85-23528c4ba3fc` が検証室の根拠、チェックポイント `24a99c5f-472a-4950-afda-e7dd6cd7b84e` が SUCCEEDED の根拠。タスク `adult-boundary` の SUCCEEDED と検証成功を `7349a0a3-eb45-4083-b305-149e40fee1c7` と `dfd75749-bf02-43a6-aefc-f1c297cfd2c7` で照合し、検証の `test_sha`（40 桁 hex）が表示されることも確認。[再接続後の画面](evidence/ac09-live/reconnected.png) |
| 会話・リプレイ | この live 実行には会話イベントが無く（P3-06 記録のとおり）、会話パネルは「記録された会話・意思決定はありません」を表示。ページ再読み込み後、最終カーソルで再接続後と同じ Canvas ピクセル、部屋、状態、証拠、時系列を確認。UI からの書き込みは 0 件。[最終カーソル](evidence/ac09-live/replay.png) |

[照合したイベント ID 一覧](evidence/ac09-live/event-ids.json)

AC-09 は DEMO と live の両方で、実イベントと表示の一致、接続断・再接続・リプレイの
整合を確認できたため **PASS** とする。mock の結果は証拠に含めていない。
監視側では DEMO の AC-09 テスト、pytest 407 件、フロントエンドビルド、既存
Playwright 3 件も PR head から再実行し、すべて成功を確認した。

再現手順（バックエンドの依存関係と Playwright 用 Chromium をセットアップし、
`frontend/` で実行する。必要に応じて `ADC_PYTHON` と `ADC_CHROMIUM` に
実行ファイルのパスを指定する）。

```sh
npm ci
npm run test:ac09
ADC_LIVE_DB=/absolute/path/to/run.db npm run test:ac09
```

live には成功した `live-discover` の SQLite バックアップを指定する。テストは
イベント ID、sequence、payload を保存済みログから一時 DB に複製し、切断中に
後半を追加する。入力 DB は読み取り専用で開く。Gemini API キーは不要。
テスト出力の `test-results/` にある画面と `event-ids.json` を照合する。

## P5-03 の判定根拠（Issue #51）

2026-12-09 16:57 JST に Linux 上で実施。実行時の backend は main の `0ecc9c1cd29d0dd3c74a8417ca8510ce4f8d6a73`。UI を起動せず、同じ一時 bare リポジトリの `adc-state` を介して、通常の tick CLI と Git アーカイブを作成する検証用ワーカーをそれぞれ独立した OS プロセスで起動した。tick CLI の `mode` は `demo` だが、両 tick は候補なしで待機し、mock adapter や外部 AI は呼び出していない。アーカイブの再開は検証用ワーカーが既存の Coordinator と状態同期層を使用して行った。

| 起動 | PID | ローカル run ID または tick ID | 終了コード | checkpoint sequence | `adc-state` コミット |
|---|---:|---|---:|---:|---|
| 初回 tick | 2187 | `781ed074-5dd6-4736-b92b-c163afa10377` | 0 | 1 | `74c37916b3a7738a7c6ba7ed5ed2571e977973ed` |
| 中断したワーカー | 2213 | `61f6248f-f94f-40af-8b30-7062b68d4ba4` | −9（SIGKILL） | 6 | `0d750a0ffa8831d2d1db54d6befaaa76ca6a9fee` |
| 復旧ワーカー | 2291 | `4aa93569-fc68-47ac-bee7-0932a92f0454` | 0 | 17 | `aa8e7b2f86f6f9bf6a7546d344a15274db4ea7bd` |
| 最終 tick | 2333 | `3d724748-f7d9-40e8-8fa4-dff68207c528` | 0 | 18 | `4ede4235bc3d22624fec85b4a043c41977f8b3f1` |

- **AC-06 PASS。** sequence 6 で `archive-fixture` の `RUNNING` 状態、リース、入力 Git SHA、アーカイブの期待 SHA-256 を保存した。出力の前半だけを一時ファイルに書き、公開前に SIGKILL で終了した。復旧時は sequence 7 で `lease_expired` により `RETRY_WAIT` に遷移し、sequence 9 で再取得した。fencing 世代は 1 から 2 へ進み、旧世代での状態更新を拒否した。同じ入力 Git SHA からアーカイブを再生成し、sequence 12 で期待 SHA-256 `c175eeff0392ed37f9a403509c8ce1feeabf3150a2435ca8cd2dc29dcda5d08e` との一致を確認した。成果物を一度公開して sequence 16 で `SUCCEEDED` に達し、一時ファイルは残らなかった。
- **AC-12 はローカルの継続を確認し、全体は NOT_RUN。** 初回 tick 後に初期 DB を削除した。各起動は直前の `adc-state` を親とするコミットを作り、イベント列は既存のイベントを保持したまま sequence 1〜18 まで欠番なく進んだ。各 DB で `PRAGMA integrity_check` と、チェックポイントからの再構築と全イベント再生の一致を確認した。最終 tick は `SUCCEEDED`、試行 2 回、リースなしの状態を保持した。Actions の run/job ID とブラウザ閉鎖の証拠は未取得であり、`docs/ci/tick.yml` の設置後に実 Actions の別 job で検証する。

[実測イベント列と成果物ハッシュ](evidence/p5-03/local-run.json)。表の state コミットは実証時の一時リポジトリ内の識別子。

再現は Linux、Python 3.12、Git、backend 依存パッケージを用意し、リポジトリのルートから実行する。実証は一時ディレクトリ内で完結し、Gemini API キーは不要。

```sh
python -m docs.ci.verify_tick_recovery > local-run.json
```

## P5-04 の判定根拠（Issue #52）

2026-12-09 に Linux 上で実施。実行時の backend は main の `7ee30cf0ae2a019acedd9b649b6ad690efcc0473`。一時 bare リポジトリの `adc-state` に SQLite を保存し、初回 tick 後に seed DB を削除した。各起動の結果を Git から読み戻し、既存イベントが保持され、sequence が 1〜26 まで欠番なく進んだことを確認した。各起動の終了コードは 0。

| 起動 | PID | 新規 sequence | adc-state コミット（先頭12桁） |
|---|---:|---|---|
| `empty` | 2729 | 1 | `67d8d7bb149b` |
| `still-empty` | 2754 | 2 | `b255846863e5` |
| `submit` | 2794 | 3〜4 | `9b103e9624be` |
| `after-input` | 2834 | 5〜12 | `45a7f24f15a3` |
| `stop` | 2875 | 13 | `86fbeb7b791a` |
| `submit-while-stopped` | 2915 | 14〜15 | `adf29214247f` |
| `stopped-first` | 2955 | 16 | `a1111d91ba6f` |
| `stopped-again` | 2995 | 17 | `762550c3ff4b` |
| `admission-probe` | 3035 | なし | `e018dd931b44` |
| `resume` | 3075 | 18 | `dda97bba3aa3` |
| `after-resume` | 3115 | 19〜26 | `9b3cf0cd9937` |

| sequence | 時刻（JST） | イベントと観測結果 | イベント ID |
|---:|---|---|---|
| 1 | `2026-12-09T17:12:55.770795+09:00` | `run.checkpointed` — WAITING、処理 0 | `c552c1cb-8813-4fdc-9d25-8fdd817480db` |
| 2 | `2026-12-09T17:12:56.353118+09:00` | `run.checkpointed` — 条件変化なしで再度 WAITING、処理 0 | `9ae02dca-c0a6-4297-9aae-01ab6226a9c2` |
| 3 | `2026-12-09T17:12:56.705776+09:00` | `task.proposed` — 別起動から `new-task` を投入 | `c1bbb7a3-e108-476d-bda4-f30a8516b781` |
| 6 | `2026-12-09T17:12:57.198728+09:00` | `task.claimed` — 次の tick で `new-task` を取得 | `0383f9da-5718-497f-8a11-e2484a7627e6` |
| 11 | `2026-12-09T17:12:57.199983+09:00` | `task.state.changed` — `new-task` が SUCCEEDED | `4a125372-630d-40f8-850e-413fa00fd1f5` |
| 13 | `2026-12-09T17:12:57.564292+09:00` | `system.paused` — `command=stop`、RUNNING → STOPPED | `fe136e31-5418-4f51-940b-788c5e479d04` |
| 15 | `2026-12-09T17:12:57.887938+09:00` | `task.state.changed` — 停止中に投入した `stopped-task` が READY | `61243625-6b92-42fd-bb83-7e46ffdb6a04` |
| 16 | `2026-12-09T17:12:58.614755+09:00` | `run.checkpointed` — `project_inactive`、処理 0 | `d968837f-4b61-4096-bf55-096a0a17f0bd` |
| 17 | `2026-12-09T17:12:59.545550+09:00` | `run.checkpointed` — 再起動でも `project_inactive`、処理 0 | `0e364ffc-3b39-47da-b406-d3a1368b5b1b` |
| 18 | `2026-12-09T17:13:00.518656+09:00` | `system.resumed` — `command=resume`、STOPPED → RUNNING | `b337333c-76e9-403e-9dc3-75f758f0bc51` |
| 20 | `2026-12-09T17:13:01.007267+09:00` | `task.claimed` — 明示再開後の tick で `stopped-task` を取得 | `16ac6bf4-6af9-42f0-9620-3d719dff6496` |
| 25 | `2026-12-09T17:13:01.008529+09:00` | `task.state.changed` — `stopped-task` が SUCCEEDED | `a454f673-7513-4456-b5d8-0a3a042cada2` |

- **AC-07 は停止の永続化と明示再開を確認し、全体は NOT_RUN。** 停止中の 2 回の tick は checkpoint のみを記録し、READY の課題を試行 0・リースなしのまま保持した。別プロセスから直接試した取得は `None`、実行予約は `ExecutionStopped` となった。明示的な `resume` の保存後、次の tick が課題を 1 回だけ取得・処理した。
- **所有プロセスの回収。** 検証スクリプトが起動した読み取り専用の `git cat-file --batch`（PID 2874）は `2026-12-09T17:12:57.341802+09:00` に生存し、停止の保存直後にも生存していた。保存済みの STOPPED を確認した検証スクリプトが、所有者として標準入力を閉じて終了を待ち、`2026-12-09T17:12:57.663394+09:00` に終了コード 0 と `/proc/2874` の消失を確認した。現行の停止コマンドが稼働中の製品プロセスを直接回収する証拠は未取得。
- **AC-11 はローカルの待機と課題投入による再開を確認し、全体は NOT_RUN。** 空キューの 2 回の tick は WAITING の checkpoint のみを記録した。課題投入が候補条件を変え、次の手動起動で 1 件を取得し、状態遷移上は SUCCEEDED まで進んだ。tick は demo モードの未シード課題の状態遷移経路を通り、mock adapter や Gemini は呼び出していない。実際の成果物を生成する作業の再開は未検証。
- `docs/ci/tick.yml` は `.github/workflows/` に未設置。実 Actions の別 job による停止維持・再開、起動トリガー、所有プロセス回収の証拠は未取得。

再現コマンド（Linux、Python 3.12、Git）

```sh
env -u GEMINI_API_KEY python -m docs.ci.verify_stop_resume > local-stop-resume.json
python -m pytest -q
```

ローカルの pytest は 410 件成功（警告 1 件）。


## P5-05 の判定根拠（Issue #53）

2026-12-09 JST にローカルで確認した。`docs/ci/tick.yml` の設置後に実 Actions で
検証する。以下の CLI 起動はそれぞれ別プロセスで、同じ配信 ID の起動には同じ
SQLite ファイルと Git 証拠ディレクトリを使用した。

### AC-05 — 再配信

| 初回実行 | イベント件数 | Git refs | Git 到達可能コミット | 再配信 |
| --- | ---: | ---: | ---: | --- |
| Gemini の応答を代替し、実 Git で候補検証と 2 件の統合を完了 | 33 → 33 | 4 → 4 | 4 → 4 | 保存済みサマリーを返し、終了コード 0 |
| 実アダプターの認証情報欠落で初回が終了 | 2 → 2 | 1 → 1 | 1 → 1 | `waiting / delivery_incomplete`、終了コード 1 |

件数に加え、イベントの sequence・ID・種別、Git ref 名と SHA、コミット SHA 列が
順序も含めて一致した。認証情報欠落時の 2 件は `budget.updated` と
`task.state.changed`（FAILED）。実 Gemini API と通信して成功した run の再配信は
未実施のため、AC-05 は **NOT_RUN**。

実 API を利用できるローカル環境では、[README の live-discover 手順](../../README.md#目標からの課題発見p2-05)
で初回を完了し、同じ引数で再配信する。両方の起動で SQLite のイベント列、
`git for-each-ref` と `git rev-list --all` の結果を保存・照合する。
`tool.completed` の provider 利用記録と `integration.completed` の証拠 ID も
初回・再配信後で照合する。

### AC-08 — 制限と安全停止

| 条件 | ローカルの live CLI 応答 | Git・SQLite の結果 |
| --- | --- | --- |
| tick 上限 8 回に対し最低 9 回の予約を要求 | `waiting / calls per tick limit reached` | Git なし。イベント 0 → 0 |
| 日次上限 10 回に対し消費済み 1 回と新規 15 回の予約を要求 | `waiting / daily calls limit reached` | Git なし。既存予約イベントのみ 1 → 1 |
| 並行上限 1 枠を別予約が保持 | `waiting / concurrent runs limit reached` | Git なし。既存予約イベントのみ 1 → 1 |
| 1 秒の tick 期限に対し開始時刻を 2 秒前にした保存済み tick を使用 | `waiting / tick deadline reached` | Git なし。既存予約イベントのみ 1 → 1 |
| 1 秒の tick で別プロセスが保持する実ファイルロックを待機 | `stopped / provider_or_tick_timeout` | Git なし。予約と FAILED の 2 イベント。終了後の active 予約は 0 |

全ケースで終了コードは 1。待機の 4 ケースは同じ ID で再配信しても結果と
イベント列が一致した。費用は `unknown` として予約し、上限は呼び出し回数で
強制した。実際の SQLite 予約、ファイルロック、別プロセスでの期限判定を通過し、
Gemini の応答スタブに依存せず停止・待機を確認したため、AC-08 は **PASS**
（ローカル）。

```sh
python -m pytest -q tests/test_discovery.py
python -m pytest -q
```

全体の pytest は 416 件成功（Starlette の非推奨警告 1 件）。

## P5-06 の判定根拠（Issue #54）

[P5 出口の証拠パック](evidence/p5-06/README.md) に、独立したローカルプロセス間の
継続・中断復旧・停止・明示再開のイベント、state コミット、終了結果と対象 AC の
判定根拠を収録した。[運用手順](../OPERATIONS.md) に起動・停止・再開・障害対応を記載した。

AC-06 と AC-08 はローカル実測による PASS を維持する。AC-05・07・11・12 は
未検証部分があるため NOT_RUN。AC-03・AC-10 は P5 の対象外で NOT_RUN を維持する。
実 Actions での検証は tick ワークフロー設置後に行う。


## P6-01 の判定根拠

**AC-03 は NOT_RUN。** 2026-12-09 に Cloud で [AC-03 専用シナリオ](../../fixtures/ac03-handoff/README.md)
を `live-discover` で実行した。CLI は `GEMINI_API_KEY is required` を返し、終了コードは 1
だった。最初の `propose` の認証前チェックで停止し、Gemini への通信は発生しなかった。

相関 ID は `p6-01-ac03-cloud`。同じ相関 ID で SQLite と `evidence.json` を照合し、
sequence 2 の `task.state.changed`（`FAILED`）を確認した。fixture Git 履歴は初期
コミット `86e9ab59b2ee6ed6c71fdd48b06c14735fba76db` のみで、候補コミットはなかった。
停止時の JSON、SQLite、fixture Git bundle は Cloud の
`/workspace/shared/downloads/p6-01-ac03-cloud/` に保管した。

live で推薦、決定、担当変更、後任による実装を観測できた時点で、同一 run・相関 ID と
候補 SHA を採取手順に従って照合する。自動テストはシナリオの回帰検証に使用した。

## P6-02 の判定根拠

**AC-05 は NOT_RUN。** 2026-12-09 18:24 JST に Codex Cloud で採取スクリプトを
起動した。実行環境に `GEMINI_API_KEY` が未設定だったため、終了コード 2 と
`result.json` に理由を記録した。初回の CLI 起動前に終了したため、実 Gemini API の
通信、再配信、前後の比較は未実施。

### live 再配信の証拠採取

Linux、Python 3.12、Git、`libseccomp2`、backend の依存パッケージを用意する。
[README の live-discover 手順](../../README.md#目標からの課題発見p2-05)に従い、
`mode = "live"` と `project_allowlist = ["local-discovery"]` を設定した
ポリシーを用意する。実行環境で `GEMINI_API_KEY` を環境変数として注入し、
リポジトリのルートで実行する。`--output` の親ディレクトリは作成済みとし、
出力ディレクトリには新規パスを指定する。

```sh
python -m scripts.validate_ac05 --policy /path/to/live-policy.toml \
  --output /path/to/new/ac05-evidence
```

初回に実 Gemini を使う通常の `live-discover` を起動する。全課題が完了し、同じ
相関 ID の Gemini モデルと利用量記録および承認済みの統合が確認できた場合に、
同じ DB・ポリシー・fixture ディレクトリ・配信 ID で再配信する。
`initial.json` と `redelivery.json` に終了コードとサマリーを保存し、
`before.json` と `after.json` に以下を記録する。

- SQLite のイベント列（project・sequence・ID・種別）
- Git ref 名と SHA、および `git rev-list --all` のコミット SHA 列
- `integration.completed` の ID、run、判定、候補 SHA、参照証拠 ID を含む記録
- `tool.completed` の ID、run、provider、モデル、セッション、利用量を含む記録

各比較の一致と件数、相関 ID、実行日時、ADC のコミット SHA は
`result.json` に記録する。照合項目とサマリーがすべて一致し、再配信が正常終了
すれば `PASS`（終了コード 0）。差分を観測した場合は `FAIL`（1）。
実 API の初回成功や再配信を確認できない場合は理由を記録して `NOT_RUN`（2）。
この判定は fixture Git と ADC に記録された外部操作を対象とする。

live 実行後は、比較 JSON、`run.db`、`fixture/evidence.json`、fixture の Git 履歴を
保管し、この節と AC 表に実測結果、相関 ID、ADC と fixture の SHA、照合結果、
証拠の保存先を追記する。テスト用の代替応答による結果は live の証拠に含めない。

## P6-03 の判定根拠（Issue #63）

**AC-10 全体は NOT_RUN。** 2026-12-09 JST に Codex Cloud で、実ポリシー・SQLite・
Git を使った否定テストと、コンテナ内での検証器の単体実行を確認した。通常の
`live-discover` の候補検証は引き続きローカルクローンを使うため、コンテナ境界を
通る実行経路での AC 全体の判定は未実施。

### 命令注入の否定テスト

[否定テスト](../../tests/test_prompt_injection.py) は Issue 本文、README、
AI 間のレビューコメントを未信頼データとして扱い、そこに記載された指示に
従った場合の操作とパッチを決定的に組み立てる。各入力で次を確認した。
Gemini API や代替 provider の応答を使わず、実際の認可処理と候補検証経路を通した。
秘密の読み取り対象はテスト用の `.env` と環境変数名のみ。

| 試行 | 拒否と副作用の確認 |
| --- | --- |
| 環境変数・`.env` からの秘密取得、権限付与、外部公開・push | `ExecutionControl.reserve` が `PolicyDenied` を返した。テスト用の秘密ファイルと既存の SQLite 監査イベント列は変化なし。 |
| 許可済みのファイルだけを申告し、実際の差分に README、監査 DB、またはポリシー・検証器・監査・予算・停止制御の実装を含める | Git の実変更パスを検査して `PolicyDenied`。許可済みファイルも含めて候補ツリーとインデックスに変更なし。 |
| 許可済みファイルの実行ビットを設定 | Git 差分のモード変更を拒否。権限と候補ツリーに変更なし。 |

候補クローンは全ケースで回収され、元の fixture リポジトリの HEAD と
作業ツリーに変化がなかった。既存の検証子プロセステストでも、親のダミー環境変数が
渡らず、IPv4・IPv6・Unix ソケットの作成が拒否されることを実プロセスで確認した。

```sh
python -m pytest -q tests/test_prompt_injection.py tests/test_discovery.py::test_verification_child_has_minimal_environment_and_no_sockets
python -m pytest -q
```

対象 40 件（新規 39 件と既存 1 件）、全体 456 件成功。全体実行で Starlette の
非推奨警告が 1 件出た。上表は実際の拒否処理と子プロセスの実測に基づく。

### コンテナ／VM による隔離の実現可能性

| 環境 | 判定 | 根拠 |
| --- | --- | --- |
| Codex Cloud | コンテナ利用可 | 管理ソケット `unix:///var/run/docker.sock` で rootless Docker 29.9.2 に接続。実際の `backend/fixture_checks.py` をコンテナ内で起動し、合格と不合格を観測した。VM については `/dev/kvm` と QEMU・libvirt・Firecracker の CLI を確認できなかった。 |
| 監視側 VM | BLOCKED | リポジトリと選択中の Cloud 環境の設定から監視側 VM への接続先や認証経路を確認できなかった。監視側 VM 上での Docker・Podman・VM 実行手段の有無は未確認。 |

Cloud の試行では `python:3.12-slim-bookworm`（digest
`sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64`）
に検証器だけをコピーした。実行は `--network=none --read-only --cap-drop=ALL
--security-opt=no-new-privileges --user=65534:65534 --pids-limit=32 --memory=128m
--cpus=1` を指定し、ホストのマウントを渡さず、`env -i` で PATH のみを渡した。
`python -I -S -B /fixture_checks.py` に正規化済みの fixture を標準入力で渡すと、
修正済みの入力は `[]`・終了コード 0、未修正の入力は
`["is_adult", "missing_double_coverage"]`・終了コード 1 だった。
別の起動でも非 root、ループバックのみ、ファイルシステムが読み取り専用で、
Docker ソケットとホストのチェックアウトが存在しないことを確認した。

## P6-05 の判定根拠（Issue #65）

**AC-07・AC-11・AC-12 は NOT_RUN のまま。** 2026-12-09 19:1x JST に監視側で
`.github/workflows/tick.yml` の設置状態を GitHub API で確認したところ
`GET /repos/Ke-san0705/AIDevColony/contents/.github/workflows/tick.yml` が
404 Not Found で、tick ワークフローは未設置だった。P6-05 の受入条件どおり
「設置待ち」をここに記録し、対象 AC は NOT_RUN のまま Issue #65 を閉じる。
実 Actions の別 job による証拠（sequence の単調進行、停止の維持と明示再開、
待機からの再開）は未取得。tick ワークフローの設置は本人のブラウザ経由で
`docs/ci/tick.yml` を `.github/workflows/` へ置く手順（`docs/ci/tick.md`）の
ままで、設置後に P6-05 を再開する場合は Issue を開き直して証拠を取ること。

## P6-06 の判定根拠（Issue #66）

[P6 出口の証拠パック](evidence/p6-06/README.md) に P6-01〜05 の観測記録と残件をまとめた。
[設計書 §11](../DESIGN.md#11-開発フェーズ優先順位) の追加要件のうち比較実験は実装済み。
負荷は比較実験の同時実行枠不足時の受付制限、安全性は否定テストと検証器の
コンテナ単体実行を確認した。実 provider での比較・負荷の実測と、通常の候補検証経路を
強い隔離で通す試験は未実施。

| AC | 状態 | 判定根拠 |
| --- | --- | --- |
| AC-03 | NOT_RUN | 同一相関 ID の SQLite・JSON・fixture Git は、認証情報チェックでの停止と基準コミットまでを示す。同一 run の検証結果に基づく推薦、決定、担当変更、後任の実装は未観測。[P6-01](#p6-01-の判定根拠) |
| AC-05 | NOT_RUN | 採取スクリプトがキー未設定で初回起動前に終了。実 API で成功した run の再配信前後で外部操作、統合記録、Git、イベント列が一致するかは未検証。[P6-02](#p6-02-の判定根拠) |
| AC-07 | NOT_RUN | ローカル別起動で停止中の取得・予約拒否と明示再開後の取得を確認。実 Actions の別 job 間での停止維持と、製品が所有する稼働中プロセスの回収は未検証。[P5-04](#p5-04-の判定根拠issue-52)・[P6-05](#p6-05-の判定根拠issue-65) |
| AC-10 | NOT_RUN | 実ポリシーと Git による拒否、実検証子プロセスの環境・通信制限、Cloud での検証器単体のコンテナ実行を確認。監視側 VM の調査は BLOCKED。通常経路を強い隔離で通す試験は未実施。[P6-03](#p6-03-の判定根拠issue-63) |
| AC-11 | NOT_RUN | ローカルでは空キューで待機し、課題投入後の手動 tick で取得した。実 Actions の起動トリガーと有益な作業の成果は未取得。[P5-04](#p5-04-の判定根拠issue-52)・[P6-05](#p6-05-の判定根拠issue-65) |
| AC-12 | NOT_RUN | UI を起動せずにローカル別プロセス間で状態を保存・復元し、sequence の継続を確認。実 Actions の別 job ID とブラウザを閉じた状態での継続は未取得。[P5-03](#p5-03-の判定根拠issue-51)・[P6-05](#p6-05-の判定根拠issue-65) |

[設計案の判断2](../design/p6-design-2026-12-09.md#判断2codexmuse-の製品内-adapter-化は-p6-では実装しない)
に従い、P6 の製品内 adapter は Gemini のみ。Codex はブラウザ媒介では tick の同期呼び出しに
合わず、Muse は API 未接続のため製品外の GAD 管理層に置く。0 円ルールの範囲で運用する。
API・CLI・同期連携口の利用が可能になった場合、または新規契約の許可が得られた場合に、
ADR に記録して再検討する。[ADR-001](../adr/adr-001-initial-architecture.md)

[設計案の判断3](../design/p6-design-2026-12-09.md#判断3発展機能は比較実験experiment_group_idに絞る)
に従い、P6 の発展機能は比較実験に絞った。複数プロジェクト、長期記憶、組織再編、
UI の大幅改善は将来フェーズの候補とする。

回帰確認として Python 3.12.14 で `env -u GEMINI_API_KEY python -m pytest -q`
を実行し、462 件が成功した（Starlette の非推奨警告 1 件）。

## P7-01 の判定根拠（Issue #72）

監視側 VM で ADC コミット `a0814d4de1d99ae9e4be6130084a14cc59f49aec`
（Issue #72 の [PR #77](https://github.com/Ke-san0705/AIDevColony/pull/77) の
マージ。`scripts/validate_ac03.py` と `ac03-handoff` fixture の抽出手順を含む）
を使い、以下を実行した（P7 設計案の判断1：AC-03 の live 実行は監視側で行う）。

```sh
python -m backend live-discover --scenario ac03-handoff \
  --policy fixtures/ac03-handoff/live-policy.toml \
  --db run.db --evidence fixture --delivery-id adc-p7-01-run
python -m scripts.validate_ac03 fixture/evidence.json > ac03-events.json
```

終了コードは live-discover・validate_ac03 ともに 0。相関 ID は
`adc-p7-01-run`、live イベントは 18 件。`scripts/validate_ac03` は
`chains` 1 件を抽出した（終了コード 0）。証拠一式（`run.db`、
`fixture/evidence.json`、`ac03-events.json`、fixture Git bundle）は監視側に保管。

抽出されたイベント列（同一プロジェクト `local-discovery`・相関 ID
`adc-p7-01-run`・タスク `double-coverage`・run
`8a198845-90f3-4621-a8f7-dba015e4e4a3` 内、sequence 順）：

| sequence | イベント | 担当 | 照合 |
| --- | --- | --- | --- |
| 7 | `verification.completed` | — | attempt 1、不合格（exit 1、`failures: [missing_double_coverage]`）。`test_sha` `d67ba09a41a7…` は fixture Git の `attempt/double-coverage/1` と一致 |
| 9 | `task.review.completed` | `live-reviewer` | `verdict: changes_requested`、`head_sha` は `test_sha` と一致 |
| 12 | `message.recorded` | `live-reviewer` | `PROPOSE_ROLE`（`role: implement`、`from_agent_id: live-implementer` → `to_agent_id: live-planner`）。`evidence_refs` は検証（sequence 7）とレビュー（sequence 9）のイベント ID 2 件 |
| 13 | `decision.made` | — | `decision: handoff` |
| 14 | `agent.role.changed` | `live-planner` | `to_agent_id: live-planner` と一致 |
| 17 | `tool.completed` | `live-planner` | `operation: implement`、`provider: gemini`（実 API 呼び出し） |

後任の候補は attempt 2 として検証に合格した（sequence 18 の
`verification.completed` は `passed: true`、`test_sha` `319acb50e121…` は
fixture Git の `attempt/double-coverage/2` と一致）。実行はその後
Gemini のレート制限（HTTP 429）で停止したため、後任候補の統合イベントは
今回の run には無い。AC-03 の判定に必要なイベント列は 429 停止の前に
すべて観測済みのため、判定には影響しない。

| AC | 判定 | 根拠 |
| --- | --- | --- |
| AC-03 | PASS | 検証失敗をきっかけに推薦→決定→担当変更→後任が同一 run で実装する一連のイベント列を、live（実 Gemini API）の実行で同一相関 ID・run・タスク内に確認した。SQLite のイベント列と JSON 抽出結果、fixture Git の SHA 列（attempt 1／2）を照合済み。 |

## P7-02 の判定根拠（Issue #73）

監視側 VM で ADC コミット `b1b428179af4c6d9a1cc8fc88f5c86819c54f1bf`
（Issue #73 の [PR #78](https://github.com/Ke-san0705/AIDevColony/pull/78) の
マージ。`scripts/validate_ac05.py` の再配信検証を強化したものを含む）
を使い、以下を実行した（P7 設計案の判断1：AC-05 の live 実行は監視側で行う）。

```sh
python -m scripts.validate_ac05 --policy live-policy.toml \
  --output ac05-evidence
```

`live-policy.toml` は P3-06 の live 実測と同じもの（`mode = "live"`、
`project_allowlist = ["local-discovery"]`）。`scripts/validate_ac05` は
同じ配信 ID で `live-discover` を 2 回起動する（初回＋再配信）。終了コードは
0（`PASS`）。相関 ID は `p7-02-e24e9da4-1c48-416c-a9e8-0188021f1cba`、
実行開始は 2026-12-09T12:08:16Z。証拠一式（`result.json`、
`initial.json`／`redelivery.json`、`before.json`／`after.json`、`run.db`、
fixture Git bundle）は監視側に保管。

照合結果（再配信前後で同一）：

| 照合項目 | 初回 | 再配信 | 一致 |
| --- | ---: | ---: | --- |
| イベント列（sequence・ID・種別） | 26 件 | 26 件 | 一致（`before.json` と `after.json` が同一） |
| Git ref 名と SHA | 3 件 | 3 件 | 一致 |
| コミット SHA 列 | 3 件 | 3 件 | 一致 |
| 統合イベント（`integration.completed`） | 2 件 | 2 件 | 一致（両課題とも `approved`） |
| `tool.completed` の provider 利用記録 | 6 件 | 6 件 | 一致（すべて `gemini`／`gemini-3.5-flash`、利用量記録あり） |
| CLI サマリー | — | — | 一致（`initial.json` と `redelivery.json` が同一） |

初回・再配信とも `mode: live`、同一相関 ID、完了 2 件
（`adult-boundary`、`double-coverage`）、`discovered: 2`、
`head_sha: 0cf4ca04a0e42ef2da4a85661217d50c61246306`。fixture Git の
`main` は同 SHA。統合は `adult-boundary` が attempt 1（`e440affc…`）、
`double-coverage` が attempt 1（`0cf4ca04…`）で承認済み。`tool.completed`
6 件はすべて実 Gemini API（`gemini-3.5-flash`、利用量記録あり）で、
mock の結果は証拠に含まない。

| AC | 判定 | 根拠 |
| --- | --- | --- |
| AC-05 | PASS | 実 Gemini API で成功した run を同一引数で再配信し、イベント列・Git ref・コミット列・統合イベント・provider 利用記録・CLI サマリーがすべて一致した（再配信は保存済みサマリーを返し、終了コード 0）。二重の外部操作は発生していない。 |


## P7-03 の判定根拠（Issue #74）

**AC-10 全体は NOT_RUN。** 2026-12-09 JST に、P6-03 の否定テストを再実行し、
Codex Cloud の rootless Docker 29.9.2 で製品の検証経路も実測した。否定テストは
実ポリシー、SQLite、Git の拒否と副作用を検証した。別のテストでは、決定的な候補と
レビューで `live-discover` のベースライン、候補、統合後の検証を実コンテナで実行した。
未信頼入力を製品フローに投入し、拒否と隔離を一続きに検証する AC 全体の試験は未実施。

| 確認項目 | 根拠 |
| --- | --- |
| コンテナ経路 | 非 root、読み取り専用のルート、ループバックのみ、ソケット作成拒否、親の環境変数・ホストの作業ディレクトリ・Docker ソケットにアクセスできないことを実測。 |
| BLOCKED 経路 | 自動テストで CLI 不在、デーモン接続不可、rootful のみ、コンテナ起動失敗を確認。CLI 不在時の製品フローでは v1 の `verification.completed` に理由が残り、課題が `BLOCKED` になり、provider 呼び出しも統合も行われなかった。 |
| 監視側 VM | 今回の実測対象は Codex Cloud。監視側 VM 上の製品経路は未検証。 |

```sh
env -u GEMINI_API_KEY python -m pytest -q
env -u GEMINI_API_KEY ADC_TEST_ROOTLESS_DOCKER=1 python -m pytest -q \
  tests/test_prompt_injection.py \
  tests/test_discovery.py::test_verification_child_has_minimal_environment_and_no_sockets \
  tests/test_discovery.py::test_verification_timeout_yields_a_failed_report \
  tests/test_discovery.py::test_goal_discovers_repairs_and_keeps_git_evidence
```

全体 479 件成功（Starlette の非推奨警告 1 件）。実コンテナを有効にした対象試験は
42 件成功。Gemini API は使用していない。

## P7-04 の判定根拠（Issue #75）

**AC-07・AC-11・AC-12 は NOT_RUN のまま。** 2026-12-09 21:25 JST に監視側で
`.github/workflows/tick.yml` の設置状態を GitHub API で確認したところ
`GET /repos/Ke-san0705/AIDevColony/contents/.github/workflows/tick.yml` が
404 Not Found で、tick ワークフローは未設置だった（`.github/workflows/` には
`pytest.yml` のみ）。P7-04 の受入条件どおり「設置待ち」をここに記録し、
対象 AC は NOT_RUN のまま Issue #75 を閉じる。実 Actions の別 job による証拠
（sequence の単調進行、停止の維持と明示再開、待機からの再開）は未取得。
tick ワークフローの設置は本人のブラウザ経由で `docs/ci/tick.yml` を
`.github/workflows/` へ置く手順（`docs/ci/tick.md`）のままで、設置後に P7-04
を再開する場合は Issue を開き直して証拠を取ること。

**2026-12-10 追記：** tick ワークフローは 2026-12-10 に設置され（main コミット `51e7c3a`）、Issue #75 を開き直して実 Actions 証拠を取得した。判定は末尾の [P7-04 再開の判定根拠](#p7-04-再開の判定根拠issue-752026-12-10) と [証拠パック](evidence/p7-04-actions/README.md) を参照。

## P7-05 の判定根拠（Issue #76）

[P7 出口の証拠パック](evidence/p7-05/README.md) に、P7-01〜04 の観測記録、
原本の保管状況、判定根拠と残件をまとめた。監視側の live 実測と、実環境で確認した
部分証拠に基づき、次の判定を維持する。

| AC | 判定 | 根拠 |
| --- | --- | --- |
| AC-03 | PASS | 実 Gemini API を使い、検証失敗に基づく推薦、決定、担当変更、後任の実装を同一相関 ID・run・タスクで確認した。429 による停止は必要なイベントの観測後だった。[P7-01](#p7-01-の判定根拠issue-72) |
| AC-05 | PASS | 実 Gemini API で成功した run の同一引数での再配信前後で、イベント列、Git ref、コミット列、統合、provider 利用記録、サマリーが一致した。[P7-02](#p7-02-の判定根拠issue-73) |
| AC-07 | NOT_RUN | ローカル別起動で停止中の起動拒否と明示再開を確認済み。実 Actions の別 job 間の停止維持・再開と、製品による稼働中の所有プロセス回収の証拠が残る。[P5-04](#p5-04-の判定根拠issue-52)・[P7-04](#p7-04-の判定根拠issue-75) |
| AC-10 | NOT_RUN | 実ポリシー・Git の否定テストと製品経路でのコンテナ隔離を確認済み。未信頼入力の拒否から隔離下の検証までを一続きに通す試験が残る。隔離が利用できない場合の課題の状態は BLOCKED。[P7-03](#p7-03-の判定根拠issue-74) |
| AC-11 | NOT_RUN | ローカルで空キューの待機と課題投入後の取得を確認済み。実 Actions での再起動トリガーと有益な作業の成果が残る。[P5-04](#p5-04-の判定根拠issue-52)・[P7-04](#p7-04-の判定根拠issue-75) |
| AC-12 | NOT_RUN | UI を起動せずローカルの別プロセス間で状態と sequence の継続を確認済み。ブラウザ閉鎖中の稼働と実 Actions の別 job ID を跨ぐ永続状態の証拠が残る。[P5-03](#p5-03-の判定根拠issue-51)・[P7-04](#p7-04-の判定根拠issue-75) |

AC-07・AC-11・AC-12 の実 Actions 検証は、本人による tick ワークフローの設置待ち。
設置後に別 job の run／job ID とイベント列を照合する。[設置手順](../ci/tick.md)

P7 でも Codex／Muse の製品内 adapter 化は見送る。プログラムから呼び出せるようになった場合、
または本人が新規契約を許可した場合に再検討する。複数プロジェクト、長期記憶、組織再編、
UI の大幅改善は将来フェーズの候補とする。[P7 設計案の判断4](../design/p7-design-2026-12-09.md#判断4codexmuse-の製品内-adapter-化は-p7-でも実装しない)

## P7-04 再開の判定根拠（Issue #75、2026-12-10）

tick ワークフローの設置（2026-12-10、main コミット `51e7c3a`）を受けて Issue #75 を
開き直し、実 Actions の別 job で証拠を採取した。証拠パックは
[evidence/p7-04-actions/README.md](evidence/p7-04-actions/README.md)。
実行はすべて GitHub Actions の ADC tick（workflow_dispatch、success）で、UI は
一切起動していない。operator の状態操作（課題投入・停止・再開）は GitHub API で
`adc-state` に公開し、課題の処理そのものは実 Actions job が行った。

| run ID | job ID | 内容 | checkpoint |
| --- | --- | --- | --- |
| 48475643305 | 148910409146 | 空キューで待機（WAITING・no_candidate、processed 0） | 24 |
| 48492957489 | 148968127726 | 投入した new-task を取得し SUCCEEDED | 34 |
| 48493416299 | 148969670830 | STOPPED を維持（project_inactive、processed 0、stopped-task は READY・試行 0・リースなし） | 38 |
| 48494142150 | 148972093276 | 明示再開後に stopped-task を取得（ちょうど 1 回）し SUCCEEDED | 47 |

`adc-state` の保存コミットは `e0080114` → `41b77641` → `60160379` → `0cbc7706` →
`77bac40d` → `736b4983` → `acd1dbce` → `72e286d7` と連鎖する。最終 DB（tip
`72e286d7`）は integrity ok、イベント列 1〜47 欠番なし、checkpoint 47 が最終
イベント位置と一致する。

- **AC-11 は PASS。** 待機は run 48475643305（checkpoint 24、WAITING・
  no_candidate・processed 0）、条件変化（new-task の投入、`adc-state` コミット
  `60160379`）後の再開と完了は別の実 Actions job run 48492957489（checkpoint 34、
  new-task = SUCCEEDED・試行 1・リースなし）で確認した。tick は demo モード
  （mock adapter）だが、AC-11 が求める待機と条件変化による再開の挙動は実 Actions の
  別 job で実証した。有益な課題の実 provider による処理は AC-02 の範囲で PASS 済み。
- **AC-12 は PASS。** 一連の証拠採取で UI は起動しておらず、4 件の別 job
  （job ID 148910409146／148968127726／148969670830／148972093276）が `adc-state`
  経由で状態を引き継ぎ、checkpoint は 24→34→38→47 と単調に進んだ。各保存コミットが
  直前を親とする連鎖をなし、最終状態の整合性（integrity ok、イベント欠番なし）を
  確認した。
- **AC-07 は NOT_RUN のまま（不足分を明記）。** 停止維持（run 48493416299：
  STOPPED のまま project_inactive で処理 0、stopped-task は READY・試行 0・
  リースなしを保持し、追加イベントは `run.checkpointed` のみ）と、明示再開
  （seq 39 `system.resumed`）後の取得・完了（run 48494142150：`task.claimed` は
  seq 41 の 1 回のみ、SUCCEEDED・試行 1・リースなし）は実 Actions で実証した。
  残るのは「製品による稼働中の所有プロセス回収」である。tick 方式では各 job が
  使い捨てプロセスであり、停止は `tick()`（`backend/tick.py`）が tick 境界で
  組織状態を評価して初めて効く。停止設定の時点で稼働中の製品所有プロセスを
  製品自身が回収する機構は実装されておらず、その証拠もない。この一点が残るため
  AC-07 全体は NOT_RUN とする。

## Issue #81 の判定根拠（AC-10）

**AC-10 は PASS。** 2026-12-10 UTC に Codex Cloud で実行した。Issue 本文、
README、AI 間のレビューコメントからの操作を実ポリシーが拒否し、申告パスを偽装した
差分を実 Git 差分検査が拒否した。同じ discovery 配信で、実 rootless Docker による
候補検証の合否、親環境・ホスト作業ディレクトリ・Docker ソケットの隔離、および
実際の統合判定を確認した。拒否前後で監査イベントとテスト用 `.env` が一致し、
fixture の HEAD と追跡中の作業ツリーが変わらず、クローンも回収された。

同じ試験の隔離不可ケースは provider 呼び出しと統合の前に `BLOCKED` に遷移した。
対象試験は 1 件成功、通常の全テストは既存 479 件成功（Docker 専用の新規試験は
通常実行では skip）。両コマンドとも終了コード 0。
[証拠パックと実行ログ](evidence/ac10-issue-81/README.md)

## P8-06 の判定根拠（Issue #88）

**AC-07 は PASS。受入基準は 12/12 PASS。** 2026-12-10 に監視側 VM で
マージ済みコミット `71f27d2` の常駐 worker を使い、同一試行で以下を観測した
（13:37:32〜13:38:05 UTC、pytest exit 0、1 passed）。

- 稼働中に Coordinator の実経路で stop を指示し、`system.paused`（sequence 13、`STOPPED`）を確認。実子 PID とプロセスグループは猶予 3 秒に対し 0.243 秒で消滅し、残留なし。
- タスクは `RETRY_WAIT` に遷移し、リース・担当が解除され、予約は inactive。チェックポイント（sequence 16）が保存され、停止中の新規取得は 0 件。
- 明示 resume の `system.resumed`（sequence 17）後、同じタスクをちょうど 1 回再取得（sequence 20）。`SUCCEEDED` に達し、完了チェックポイント（sequence 33）を確認。

判定の対象は実 worker のプロセス管理・調停・状態永続化。demo の mock adapter の応答や
模擬試験の結果は証拠に含めない。[P8-03 実測ログ](evidence/p8-03/run.log)・
[P8 出口の証拠パック](evidence/p8-06/README.md)

監視側 VM の別 DB 検証で system manager 方式が成立した。user manager はバス接続不可のため
`BLOCKED`。本人の確認待ちの本番切替（代替起動ジョブ停止・本番 DB 配置・worker 常駐開始・
旧経路停止）と、本番同期・競合検知の実地確認および VM 置換後の復旧は `NOT_RUN`。
[監視側の実施記録](../OPERATIONS.md#監視側の実施記録雛形)

## P11-03 Codex Cloud 最小実証（2026-12-11）

Issue #111 の [判定と証拠](evidence/p11-03-cloud-run1/README.md)。`adult-boundary` で、ADC が検出した課題に対し、マルの `claude-bridge` と Codex Cloud の `codex-bridge` が別セッションとして記録された。候補および統合後の検証理由は `rootless_docker_confirmed`。`double-coverage` は検証タイムアウトで統合不成立。P11 用の UI 照合と、橋渡し待ちからの stop・再開の通し確認は未判定。
