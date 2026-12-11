# P11-03 Codex Cloud 実証

Issue #111、delivery ID `p11-03-cloud-run1`。実行元は `4727d3a5283f5c8fd6e20c76291b727f233722f8`。設計書の2026-12-11 19:54改訂に従った。

**判定は部分成功。** 1件で一続きの成功経路を確認した。指定の実行は別 tick でもう1件を検出し、全体は `discovered=2`、`completed=["adult-boundary"]`、終了コード1だった。

| finding | propose → implement | 信頼側検証 → review → 統合 |
| --- | --- | --- |
| `adult-boundary` | マルが提案し、Codex が18歳を含む境界に修正 | baseline は `is_adult` で失敗。候補合格 → マル承認 → 統合後検証合格 → fixture へ統合 |
| `double-coverage` | マルが提案し、Codex が `-3 → -6` と `4 → 8` のケースを追加 | baseline は `missing_double_coverage`。初回候補合格 → マル承認 → 統合後検証で `test_timeout`、ロールバック。再試行では同じ差分を再提出し、候補検証で `test_timeout` → マル承認 → 検証ゲートが統合を拒否 |

開始時に `docker info` の `name=rootless` と指定ダイジェストのイメージの pull 成功を確認した。実行中の7件の `verification.completed` はすべて `reason=rootless_docker_confirmed`。検証の合否は個別の `passed` と `failures` を参照。

ADC のホストと実装者は同じ Codex Cloud セッション。実装者の `codex-bridge` とマルの `claude-bridge` の `session_ref` は `events.json` に記録した。マルの提案とレビューはこのタスク会話から中継し、レビューには `diff` と `criteria` のみを渡した。独立した検証は ADC の隔離コンテナが実施した。

| 受入項目 | 証拠と判定 |
| --- | --- |
| 1 / 5 実 AI での一続きの実行 | `adult-boundary` で成立。両課題の結果は上表のとおり |
| 2 / AC-09 UI 照合 | 改訂設計の VM 側での撮影・照合待ち |
| 3a 期限切れ | 橋渡し単体テストで `ProviderTimeout`、遅延結果の拒否と次 attempt を確認 |
| 3b 不正結果 | 橋渡し単体テストで ID・スキーマ・許可外パス等の拒否を確認 |
| 3c 冪等性 | 橋渡し単体テストで claim 済みリクエストと最初の受理結果の再利用を確認 |
| 3d stop と再開 | 橋渡し単体テストで STOPPED / PAUSED 中の claim 抑止、全体テストで worker 子プロセスの回収と再開を確認。橋渡し待ちの実フローでの通し確認は未実施 |
| 4 pytest / CI | 橋渡し27件成功。全体520件成功、1件スキップ。証拠PRの CI は GitHub Checks を参照 |

- `live.json`、`live.stderr`、`live.exit-code` は実行結果。
- `events.json` はイベント抜粋。`discovery.db` は整合性チェック済み SQLite スナップショット。
- `queue-index.json` は終了後の4ディレクトリの一覧。`queue/` に各 JSON を収録した。処理済み request と claim は `done/` の識別レコードと `completed-claimed-*.json` に残る。
- `bridge-pytest.log`、`full-pytest.log`、`policy.toml`、`docker-*.json` はテストと実行条件。
- `fixture-final/` と `fixture-history.txt` は evidence 内に統合された fixture の最終状態とコミット履歴。
