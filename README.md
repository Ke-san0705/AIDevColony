# AI Dev Colony（ADC）

複数の AI が自律的に課題発見・議論・実装・レビュー・統合を継続し、ユーザーは 2D 箱庭 UI でその様子を観察する基盤。

- 設計書：[docs/DESIGN.md](docs/DESIGN.md)
- アーキテクチャ決定：[docs/adr/adr-001-initial-architecture.md](docs/adr/adr-001-initial-architecture.md)
- 進捗：[docs/progress/STATUS.md](docs/progress/STATUS.md)
- バックログ：[docs/progress/BACKLOG.md](docs/progress/BACKLOG.md)
- 受入基準の状態：[docs/progress/VALIDATION.md](docs/progress/VALIDATION.md)
- 決定ログ：[docs/decision-log.md](docs/decision-log.md)

## 起動方法

P1（実行核）の実装後に追記する。

## 開発方式

GAD（Muse＝管理、Codex＝実装、Gemini＝独立レビュー、GitHub Actions＝検証）で開発する。ADC 本体は本リポジトリ内に分離して実装し、既存 GAD の資産は変更しない。
