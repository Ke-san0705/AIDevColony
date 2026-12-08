# ADR-001：ADC 初期アーキテクチャ

- 状態：Accepted（P0、2026-12-08）
- 根拠：ADC 開発設計書 v0.1 §4.2（暫定推奨）、P0 調査結果（p0-investigation-2026-12-08.md）
- 対象リポジトリ：Ke-san0705/AIDevColony（独立リポジトリ。既存 GAD 資産とは分離）

## D1. Backend は Python 3.12 + FastAPI + Pydantic

- 決定：Backend は Python / FastAPI、スキーマは Pydantic の型付きモデルで定義する
- 理由：
  - 本 VM の Python は 3.12.3 で、既存 GAD の評価基盤（gemini-eval.yml の setup-python 3.12、scripts/gemini_eval.py）と同じ版・同じ言語資産がある
  - 既存 AI Dev Orchestrator も Python 系であり、概念の移植がしやすい
  - イベント契約（設計書 §7）を Pydantic モデルとして単一の正にでき、Backend・テスト・将来の adapter が同じ定義を共有できる
- 却下した代替案：
  - TypeScript/Node の単一言語構成：フロントと揃う利点はあるが、GAD の既存 Python 資産（評価スクリプト、Gemini ヘルパー）と分断される。フロントは D2 で独立させる
  - Go 等の新規言語：既存資産がなく、設計思想 E「新技術は1作品に1つまで・実績構成を既定」にも反する

## D2. Frontend は React + TypeScript + Vite、2D 描画はまず軽量 Canvas

- 決定：Frontend は React + TypeScript + Vite（GAD の既定構成）。P4 の箱庭描画は、まず軽量 Canvas 実装で始め、Phaser 導入は P4 着手時に必要性（スプライト管理・アニメーション量）を実測してから別 ADR で判断する
- 理由：既存3作品と同型で Codex/Gemini の実装・評価の精度が最も高い。描画エンジンの先行導入は P1〜P3 の実行核の検証を遅らせる
- 却下した代替案：Phaser を初期から採用（設計書の候補だが、実行核が固まる前にゲームエンジンの作法を持ち込むリスクが大きい）

## D3. DB は SQLite（WAL）から開始し、リポジトリ層で差し替え可能にする

- 決定：P1〜P3 の DB は単一プロセス前提の SQLite（WAL モード）。DB アクセスはリポジトリ層に閉じ、PostgreSQL への移行（方式B・複数 worker 時）を P5 で判断する
- 理由：
  - 本 VM で sqlite3（3.45.1）が即利用可能で、追加のホスティングや本人作業（Supabase プロジェクト作成）が不要
  - 設計書 §4.2 も単一プロセスの開発・デモは SQLite を推奨している
  - イベントは追記型テーブル＋プロジェクト単位の単調 sequence で持ち、状態はイベントから再構築可能にするため、DB 移行時もイベント列ごと移せる
- 却下した代替案：
  - 最初から Supabase/PostgreSQL：作品ごとに DB を分ける方針上 ADC 用プロジェクトの新規作成（本人作業）が必要で、P1 の開始が遅れる。方式B の段階で再評価する
  - GitHub Actions の cache/artifact を状態置き場にする：設計書 §9.2 で禁止されている（唯一の重要状態の保管先にしない）

## D4. 実行は方式A（有限 tick）を最初の稼働形とし、tick エンジンは環境非依存にする

- 決定：実行の中核は「1回で有限ステップだけ進む `tick`」とし、tick エンジンはローカル CLI・GitHub Actions・将来の常駐 worker のどこからでも呼べる同一エントリポイントにする。P1 ではローカル実行で検証し、Actions からの `workflow_dispatch` 起動は P1 後段〜P5 で配線する（ワークフローファイルの設置はブラウザ経由という GAD の制約に従う）
- 理由：方式A は追加費用・新規契約なしで既存権限内に収まる。tick を環境非依存にしておけば方式B（常駐 worker）へ移すとき実行核を作り直さずに済む
- 制約（設計書 §9.2 の遵守）：
  - 自己 dispatch の連鎖や無限ループを作らない。再開は明示的 dispatch、許可範囲内の schedule、または起動時の再調停による
  - tick 間の状態は D3 の DB に置く。Actions の一時ディスクにしか状態がない構成にはしない（方式A の永続ストアの最終決定は P5。候補は調査書 §3.2 のとおり）
  - Actions の schedule は遅延・欠落があり得る前提で、起動時に未処理タスクを再調停する

## D5. イベント契約は設計書 §7 を正とし、スキーマ v1 を固定する

- 決定：イベントの JSON 形式（schema_version / event_id / sequence / timestamp / type / 相関 ID 群 / payload）と最低限のイベント種別は設計書 §7 を正とする。Pydantic モデルで検証し、未知の schema_version は拒否する
- 理由：P1 の時点から UI（P4）と互換な契約を固定することが設計書 §11 の指示であり、後からの契約変更は投影・リプレイ全体に波及する
- 運用：契約の変更は新 schema_version と ADR で行う。秘密・プロンプト全文・内部推論・巨大ログは payload に載せず、証拠への参照のみを載せる

## D6. Provider Adapter はインターフェース先行、P1 は mock のみ

- 決定：Provider Adapter の共通インターフェース（提案・実装・レビューの各操作、タイムアウト、利用量の標準化）を P1 で定義し、実装は mock adapter のみとする。最初の実 adapter は Gemini API（P2。API ヘルパーで生成と利用量計測が実測済みのため）
- 理由：Codex Cloud はプログラム的な API がなくブラウザ媒介のみ、Muse は API 未接続であることが P0 で判明した。実 adapter の形を P1 で決め打ちすると手戻りになる
- 却下した代替案：P1 から Codex を adapter として組み込む（呼び出し手段が存在しない）。Codex は当面 GAD の開発主体としての役割に留め、ADC 製品内 adapter への組み込みは P2 で再検討する

## D7. 状態機械は設計書 §6 の状態集合をそのまま実装する

- 決定：タスク状態（PROPOSED〜CANCELLED の12状態）と組織状態（RUNNING〜DEGRADED の8状態）を別管理とし、遷移表をコードで明示する。リース・有効期限・fencing token・idempotency_key は §6.4 のとおり P1 で実装する
- 理由：AC-05〜08 の検証はこの状態機械と制御層に直接対応する。状態を減らしたり独自に変えると受入条件との対応が崩れる

## D8. ポリシーと予算は設定ファイル＋予約方式

- 決定：ポリシーは設計書 §10.1 の初期値を初期設定とし、バージョン付きで保持する。予算は「並行実行前に消費を予約する」方式とし、費用が取得できない provider では費用を `unknown` とし、呼び出し回数・同時実行数・時間の上限で代替制限する
- 理由：§10.1 の要件（上限の競合突破防止、unknown の扱い）を満たす最小の実装方式のため。ポリシー自体の自動書換えは禁止（allow_policy_self_modify: false を初期値とする）

## 影響と見直し条件

- 本 ADR は P1 の着手条件であり、P2 着手時に D6（実 adapter の構成）を、P4 着手時に D2（Phaser 要否）を、P5 着手時に D3・D4（永続ストアと常駐化）を再評価する
- 既存 AI Dev Orchestrator のリポジトリへアクセスできるようになった場合は、コード再利用の可否を新しい ADR で判断する（本 ADR は再利用なしを前提とする）
