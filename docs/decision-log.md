# 決定ログ（AI Dev Colony）

設計・進行に関する決定を記録する台帳。

| 日付 | 決定 | 備考 |
|---|---|---|
| 2026-12-08 | 設計書 v0.1 と GAD 投入指示に基づき開発開始。P0（調査・ADR・バックログ・AC 対応付け）完了 | 正本は docs/DESIGN.md、ADR は docs/adr/adr-001-initial-architecture.md |
| 2026-12-08 | ADC は独立リポジトリ Ke-san0705/AIDevColony で開発し、既存 GAD 資産とは分離する | ADR-001 |
| 2026-12-08 | 初期アーキテクチャは ADR-001 のとおり（Python/FastAPI、SQLite、方式A tick、P1 は mock adapter のみ） | P2/P4/P5 着手時に各決定を再評価する |
| 2026-12-08 | PAT の対象範囲：Ke-sangame、TodayRouteMap、ColorCalc、AIDevColony（書き込み可） | トークン名は Ke-sangame2。.github/workflows/ 配下は PAT で書けないため対象外 |
