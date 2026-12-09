# AC-03 の live シナリオ

`ac03-handoff` は成人判定が修正済みの fixture から開始し、`double-coverage`
だけを発見する。初回の実装担当には `double(-2) == -4` のケース 1 件を追加する
部分提出を依頼する。信頼側の検証では異なる入力が 2 件必要なため、この候補は
`missing_double_coverage` で不合格になる。レビュー担当にはその検証結果を渡し、
不合格時に planner への引き渡しを推薦するよう求める。推薦が返れば、既存の
Coordinator 経路で担当を変更し、planner が同一 run 内で元のベースから完全な候補を
実装する。再作業は 1 回まで。推薦と後任の実装は Gemini の応答に依存する。

## 採取手順

監視側の live 環境で `GEMINI_API_KEY` をプロセス環境に注入した状態で、
リポジトリのルートから実行する。

```sh
run_root=$(mktemp -d)
python -m backend live-discover --scenario ac03-handoff \
  --policy fixtures/ac03-handoff/live-policy.toml \
  --db "$run_root/run.db" --evidence "$run_root/fixture" \
  --delivery-id "${run_root##*/}"
```

CLI 終了後、初期化済みの fixture で以下を実行する。

```sh
git -C "$run_root/fixture" bundle create "$run_root/fixture.bundle" --all
git -C "$run_root/fixture" bundle verify "$run_root/fixture.bundle"
git -C "$run_root/fixture" log --all --oneline --decorate
sqlite3 "$run_root/run.db" "
  SELECT sequence, event_id, run_id, type, agent_id, payload
  FROM events WHERE mode = 'live' AND correlation_id = '${run_root##*/}'
  ORDER BY sequence;"
```

イベント列は保存済みの JSON から抽出できる。抽出時に API キーは不要。

```sh
python -m scripts.validate_ac03 "$run_root/fixture/evidence.json" \
  > "$run_root/ac03-events.json"
```

出力の `chains` には、同一プロジェクト・相関 ID・タスク・run 内で、初回の検証失敗、
同じ候補のレビュー、推薦、決定、担当変更、後任の実装完了を順に含むイベント列が入る。
終了コードは抽出ありで `0`、該当なし（`chains: []`）で `1`、入力エラーで `2`。
監視側が live 実行の証拠と照合し、AC-03 の判定を記録する。

同じ実行の `fixture/evidence.json`、SQLite（WAL が残っていれば同梱）、および
`fixture.bundle` を保管する。SQLite のイベント列を JSON と照合し、以下を確認する。

1. `double-coverage` の attempt 1 の `verification.completed` が不合格で、検証 SHA
   が Git の `attempt/double-coverage/1` と一致する。
2. `task.review.completed` が同じ候補 SHA を参照する。レビュー担当による
   `message.recorded`（`PROPOSE_ROLE`）、`decision.made`（`handoff`）、
   `agent.role.changed` がこの順に続き、`evidence_refs` が検証とレビューのイベント ID
   を指す。
3. 参考にした検証から後任の `tool.completed`（`operation = implement`、
   `provider = gemini`）まで、`correlation_id`、`run_id`、`task_id` が一致する。
   新担当は `to_agent_id = live-planner` と一致する。後任候補が統合された場合、
   attempt 2 の検証 SHA を `attempt/double-coverage/2` と `main` にも照合する。

判定と根拠を [VALIDATION.md](../../docs/progress/VALIDATION.md#p6-01-の判定根拠) に
記録する。必要なイベントを観測できなければ AC-03 は `NOT_RUN` とし、停止理由または
欠けたイベントを記録する。
