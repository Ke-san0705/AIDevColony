# P11 マル側ブリッジ監視

対象は `local-discovery` の隔離 fixture。実装は `codex-bridge`（既存 GAD）、レビューは `claude-bridge`（マル）、課題発見は既存 Gemini を使う。許可する課題は `adult-boundary` の `eligibility.py` と `double-coverage` の `cases.json` の修正、およびその候補のレビュー。対象パスはどちらも `fixtures/demo-repo/` 配下。実装権限は隔離 fixture に限定し、ADC 本体や実リポジトリへの公開・マージ、ポリシー・検証器・監査・予算・停止制御の変更は不可。既存のサインイン済み Chrome と利用枠で行う（0 円、新規契約なし）。

## 設置

実証専用の既存 SQLite DB を用意し、DB ごとに専用のキューを同一ファイルシステムの非公開ディレクトリに置く。マル側には DB の読み取りアクセスとキューの読み書きアクセスを付与する。`live-discover`、監視、`serve` の `--bridge-dir` を揃える。省略時はいずれも DB の隣の `bridge/`。新規パスを使う実証では ADC が最初の橋渡し呼び出し時にキューを作成する。

```sh
python -m backend live-discover --db "$db" --policy "$policy" --evidence "$evidence" \
  --implementer-adapter codex-bridge --reviewer-adapter claude-bridge --bridge-dir "$queue"
python -m backend serve --db "$db" --bridge-dir "$queue"
```

マル側監視ジョブの周期実行例（cron、1 分ごと）。絶対パスを実機に合わせ、ジョブ出力の `request_id` をマル側の非公開の処理通知へ渡す。実証の時間内だけ設置し、通知待ちを含めて期限内に処理できることを確認する。手動トリガーにも同じ `scan` を使える。

```cron
* * * * * cd /absolute/AIDevColony && /absolute/venv/bin/python -m backend.bridge_monitor --db /absolute/discovery.db --bridge-dir /absolute/bridge scan
```

## 1 回の処理

1. `scan` が `requests/` を確認し、状態 DB を読み取り専用で照会する。`RUNNING` のときだけ、該当する v1 イベントとアダプターのリクエスト記録を照合して許可済み操作を選ぶ。`STOPPED` / `PAUSED`、その他の非稼働状態、DB 未確認時は claim しない。
2. `scan` は `requests/<id>.json` を `claimed/<id>.json` へ原子的に rename し、勝った実行者にだけ `request_id` を返す。同じ操作を並行に走らせない。競合で rename に失敗した側は触らず、`{}` の場合は次の周期まで待つ。通知を見失った場合は `claimed/` の ID と既存 GAD タスクを照合し、所有者と実行有無を確認する。確認できない仕事を再投入しない。
3. マルは下記の `input` を読んで作業する。外部 AI が実際に作業を開始した時に `active` を実行し、継続を確認できる間だけ 30 秒未満の間隔で更新する。ブラウザの待ち行列、PR の整理中、確認が取れない場合は `idle` で活動表示を消す。クラッシュ等で更新が途絶えれば表示は失効する。途中で停止や一時停止を確認したら新規実行・活動更新・結果返却を中断し、外部タスクのキャンセルが可能ならキャンセルする。期限内に再開する場合は先のタスクを照合して二重実行を防ぐ。
   - **implement** は `base` が ADC の実証用 `--evidence` 内の fixture コミットであることを確認する。既存 GAD のサインイン済み Chrome から、そのコミットの内容だけを持つ隔離 fixture を対象に Codex タスクを起動する。`criteria` と許可パス、必要な場合だけ `feedback` を渡す。元のベースと候補の全差分を比較し、許可ファイル以外の変更がないことを確認して Git unified diff と同順の `changed_files` を抽出する。PR が作られた場合は差分を確保後、未マージでクローズし、クローズを確認してから結果を返す。
   - **review** は `input` の候補 diff と判定基準だけをマルのレビューに使用する。実装時の会話、思考過程、テスト結果や実装者の自己評価を渡さない。判定は `approved` または `changes_requested` とし、根拠を短く `summary` に書く。
4. 要求の識別子は `claimed/<id>.json` から引き継ぐ。結果を非公開の作業ファイルに保存し `finish` で返却する。P11-01 の `BridgeResult` で検証し、一時ファイルと原子的 rename で `results/<id>.json` に公開する。既に結果がある ID と期限後の結果は返却できない。ADC が候補を隔離適用し、テストと独立ゲートを実施する。
5. `scan` は停止中も期限切れの `requests/` と `claimed/` を `done/expired-<元ディレクトリ>-<id>.json` へ移動する。元 JSON の時刻と ID が記録として残る。受理済みは `done/completed-<元ディレクトリ>-<id>.json` に移す。期限切れは実行・再投入せず、既存の `ProviderTimeout` 経路に任せる。アダプターの `.request-*` と `result-*` は照合・冪等性のため残す。

```sh
python -m backend.bridge_monitor --db "$db" --bridge-dir "$queue" input "$id"
python -m backend.bridge_monitor --db "$db" --bridge-dir "$queue" active "$id"
python -m backend.bridge_monitor --db "$db" --bridge-dir "$queue" idle "$id"
python -m backend.bridge_monitor --db "$db" --bridge-dir "$queue" finish "$id" "$result_json"
```

## 結果 JSON

`request_id`、`idempotency_key`、`provider` はリクエストの値と一致させる。`session_ref` は実際の Codex タスク ID またはマルのレビューセッション ID とし、確認できた場合のみ `model` を追加する。`completed_at` は実際の完了時刻をタイムゾーン付きで記録する。`usage.calls` は実行 1 回を表す `1`。トークンは確認できる場合のみ非負整数、不明なら `null`。費用は `"unknown"`。実行して失敗した場合は `status: "error"` と `value: null`。未実行なら架空のセッションや利用量を返さず、期限切れとして扱う。

```json
{
  "request_id": "00000000-0000-4000-8000-000000000001",
  "idempotency_key": "<request の値>",
  "provider": "claude-bridge",
  "session_ref": "<実際のレビューセッション ID>",
  "status": "ok",
  "value": {"verdict": "approved", "summary": "既存の判定を保ち、追加ケースは基準を満たす。"},
  "completed_at": "2026-12-11T10:00:00+00:00",
  "usage": {"calls": 1, "input_tokens": null, "output_tokens": null, "cost": "unknown"}
}
```

実装成功時の `value` は `{"diff":"<Git unified diff>","changed_files":["fixtures/demo-repo/eligibility.py"]}`。実行記録は橋渡し provider 名で残す。認証情報・秘密・個人情報・生ログをキュー、通知、ログ、Issue、PR、コードに含めない。キュー JSON や `input` の出力はジョブログに流さない。

AI 一覧はライブ時にキューと対応するイベントを照合する。`claimed/` への移動後も、実作業の確認が取れるまでは「橋渡し待ち」。作業中だけ「橋渡し実行中」。リプレイでは記録済みイベントを表示する。
