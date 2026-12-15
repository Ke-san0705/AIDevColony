# イベント契約 v1

[設計書 §7](DESIGN.md#7-データモデルとイベント契約) に基づく JSON イベント。
Python では `backend.events.Event` の `model_validate_json` で検証し、`model_dump_json` で直列化する。

| フィールド | 必須 | JSON の型と制約 |
|---|---|---|
| `schema_version` | はい | 整数の `1` |
| `event_id` | はい | 空白のみを禁止する文字列 |
| `sequence` | はい | 1 以上の整数。プロジェクト単位の単調性はイベントストアで保証する |
| `timestamp` | はい | タイムゾーン付き日時文字列（例 `2026-12-08T04:30:00Z`） |
| `type` | はい | 下記のイベント種別 |
| `project_id` | はい | 空白のみを禁止する文字列 |
| `agent_id` | いいえ | 空白のみを禁止する文字列または `null` |
| `task_id` | いいえ | 空白のみを禁止する文字列または `null` |
| `run_id` | いいえ | 空白のみを禁止する文字列または `null` |
| `correlation_id` | いいえ | 空白のみを禁止する文字列または `null` |
| `source` | はい | 空白のみを禁止する文字列 |
| `mode` | はい | `demo`、`replay`、`live` |
| `payload` | はい | JSON オブジェクト。空オブジェクト可 |

ID と `source` の前後の空白は除去する。省略した任意 ID は `null` になる。
書き込み時には未知の最上位フィールド、スキーマバージョン、イベント種別を拒否する。

## イベント種別

- `agent.created`
- `agent.role.changed`
- `agent.status.changed`
- `discussion.started`
- `message.recorded`
- `decision.made`
- `task.proposed`
- `task.claimed`
- `task.state.changed`
- `tool.started`
- `tool.completed`
- `experiment.completed`
- `verification.completed`
- `task.review.completed`
- `integration.completed`
- `budget.updated`
- `run.checkpointed`
- `system.paused`
- `system.resumed`
- `system.degraded`

## Payload の検証

イベント生成側は、秘密、プロンプト全文、内部推論、巨大ログを除外する。
必要な情報は安全な要約と許可済みの証拠参照（例 `"evidence_refs": ["artifact:test-report"]`）で表す。

モデルは配列内を含めて再帰的に検査する。キーはキャメルケースの境界と区切り文字をアンダースコアに統一し、小文字化して照合する。
`password`、`api_key`、`token`、`authorization`、`prompt`、`reasoning`、`raw_log` などの禁止語を含むキーは拒否する。参照・数量用の `evidence_refs`、`prompt_ref`、`log_ref`、`token_count` はキー名の検査で許可する。
キーと文字列値では、Bearer 認証、秘密鍵のヘッダー、認証情報入り URL、一部の API トークンの形式を検出して拒否する。
UTF-8 のコンパクトな JSON に換算して 16 KiB を超える payload や、NaN・無限大を含む payload は拒否する。

検査は既知のパターンを対象とする。任意の秘密を識別できるわけではないため、生成側で記録項目を選定し、検証エラーを記録する際は未加工入力を含めない。

## 後方互換と将来の v2

v1 はイベント型とペイロード項目の追加に限る。既存項目の削除や意味変更はしない。
Projection と UI は未知の型を読み飛ばし、既知の型では必要な項目だけを参照する。
表示対象の sequence に欠番が生じても、元の番号をカーソルとして使う。
書き込みと [JSONL の移行](data-compatibility.md) では未対応の型を拒否する。

v2 が必要になったら、保存済みの v1 を書き換えず、読み込み時に v1 を検証してから
upcaster で v2 の表現へ読み替える。旧 DB の固定データを使い、全件リプレイと
チェックポイントからの再開で ID・順序・投影結果が保たれることを回帰テストにする。
チェックポイントの意味が変わる場合は旧版の状態を再利用せず履歴から再構築する。
