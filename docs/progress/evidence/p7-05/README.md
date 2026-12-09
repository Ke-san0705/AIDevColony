# P7 出口の証拠パック（Issue #76）

2026-12-09 JST の P7-01〜04 の観測記録を集約した。AC の判定は
[VALIDATION.md の P7-05](../../VALIDATION.md#p7-05-の判定根拠issue-76) に記録する。
監視側の live 実行の原本は監視側保管のままとし、ここには監視報告で確認された
識別子と照合結果を記載する。mock の結果は収録しない。

判定は [設計書](../../../DESIGN.md)、[ADR-001](../../../adr/adr-001-initial-architecture.md)、
[P7 設計案](../../../design/p7-design-2026-12-09.md)、[BACKLOG の P7 節](../../BACKLOG.md#p7未検証-ac-の決着) に従う。

## P7-01 — AC-03 の live 引き渡し

監視側 VM で [PR #77 のマージコミット](https://github.com/Ke-san0705/AIDevColony/commit/a0814d4de1d99ae9e4be6130084a14cc59f49aec) を使用。
相関 ID `adc-p7-01-run`、run ID `8a198845-90f3-4621-a8f7-dba015e4e4a3`、
タスク `double-coverage` のイベントを照合した。18 件の live イベントから引き渡しを 1 件抽出した。

| sequence | 観測 |
| --- | --- |
| 7、9 | attempt 1 が検証で不合格（候補 SHA `d67ba09a41a7…`）。レビューが変更を要求 |
| 12 | `message.recorded` に検証・レビューを参照した `PROPOSE_ROLE` を記録 |
| 13、14 | `decision.made` で引き渡しを決定し、`agent.role.changed` で `live-planner` に担当変更 |
| 17、18 | 後任の `tool.completed`（Gemini の `implement`）と attempt 2 の検証合格（候補 SHA `319acb50e121…`） |

後任候補の統合前に HTTP 429 で停止した。AC-03 に必要な引き渡しと後任による実装は
停止前に観測済みで **PASS**。原本は `run.db`、`fixture/evidence.json`、
`ac03-events.json`、fixture Git bundle。[監視報告と採取手順](../../VALIDATION.md#p7-01-の判定根拠issue-72)

## P7-02 — AC-05 の live 再配信

監視側 VM で [PR #78 のマージコミット](https://github.com/Ke-san0705/AIDevColony/commit/b1b428179af4c6d9a1cc8fc88f5c86819c54f1bf) を使用。
相関 ID は `p7-02-e24e9da4-1c48-416c-a9e8-0188021f1cba`。実 Gemini API で
2 課題を完了した run を同一引数で再配信した。イベント列（26 件）、Git ref 名と
SHA（3 件）、コミット SHA 列（3 件）、承認済み統合イベント（2 件）、Gemini
利用量を含む provider 記録（6 件）、CLI サマリーがそれぞれ一致した。fixture
の main は `0cf4ca04a0e42ef2da4a85661217d50c61246306`。

再配信は保存済みサマリーを返して終了コード 0。記録された外部操作の二重化がなく
**PASS**。原本は `result.json`、`initial.json`／`redelivery.json`、
`before.json`／`after.json`、`run.db`、fixture Git bundle。
[監視報告と採取手順](../../VALIDATION.md#p7-02-の判定根拠issue-73)

## P7-03 — AC-10 の拒否と隔離

[PR #79](https://github.com/Ke-san0705/AIDevColony/pull/79) で製品の候補検証経路に
rootless Docker ランナーを追加した。P6-03 の否定テストを再実行し、実ポリシー・
SQLite・Git で拒否と副作用の有無を確認した。Codex Cloud の rootless Docker
29.9.2 では製品経路から検証子プロセスが実コンテナで動作し、非 root、読み取り専用、
通信制限、ホストの作業ディレクトリと Docker ソケットへのアクセス制限を観測した。
[否定テストの範囲](../../VALIDATION.md#p6-03-の判定根拠issue-63)・[隔離の実測記録](../../VALIDATION.md#p7-03-の判定根拠issue-74)

隔離が利用できない場合、ランナーは理由を記録して課題を `BLOCKED` にする。
監視側 VM での製品経路は未検証。未信頼入力の拒否とコンテナ隔離を同じ製品フローで
一続きに確認する試験が残っているため、AC-10 全体は **NOT_RUN**。

## P7-04 — 実 Actions の設置待ち

2026-12-09 21:25 JST に監視側が GitHub API で `.github/workflows/tick.yml` を
確認した結果は HTTP 404。P7-05 着手時の main の同ディレクトリも
`pytest.yml` のみだった。Issue #75 は設置待ちを記録してクローズ済み。
[Issue #75 の確認記録](https://github.com/Ke-san0705/AIDevColony/issues/75#issuecomment-7550923199)・[P7-04 の判定根拠](../../VALIDATION.md#p7-04-の判定根拠issue-75)

| AC | 判定 | 残件 |
| --- | --- | --- |
| AC-07 | NOT_RUN | 実 Actions の別 job による停止維持、新規作業の起動拒否、所有プロセスの回収、明示再開を確認する |
| AC-11 | NOT_RUN | 空キューでの待機から、条件変化に伴う実 Actions の起動トリガーを経て有益な作業を完了することを確認する |
| AC-12 | NOT_RUN | ブラウザを閉じた状態での稼働、別 job ID を跨ぐ永続状態と sequence の単調進行を確認する |

本人がブラウザ経由で `docs/ci/tick.yml` を設置した後、実 Actions の
run／job ID とイベント列を採取する。[設置と検証手順](../../../ci/tick.md)
