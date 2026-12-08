# AI Dev Colony（ADC）開発設計書

- 版：v0.1 / 2026-12-08
- 開発主体：既存 GAD（管理 Muse・実装 Codex・独立レビュー Gemini・GitHub Actions）
- 対象：自律型マルチAI開発基盤および箱庭型観察Web UI
- 文書の位置付け：GADに投入する要求仕様兼初期設計。実装前に既存環境を確認し、変更が必要な設計はADRに記録する。

## 1. 背景・目的

ユーザーが個々の開発タスクを指示・承認しなくても、複数のAIが自律的に課題を発見し、議論、役割分担、実装、試行、評価、修正、成果統合を継続できる環境を構築する。ユーザーは箱庭を眺めるように実際の開発活動を観察し、必要に応じて停止、目標変更、指示、介入ができる。

単なる開発管理ダッシュボード、会話シミュレータ、または固定順序のAIパイプラインではない。AIの意思決定が実際のGit操作、実行、テスト、レビュー、成果物に結び付き、その結果が次の意思決定に反映されることを中核とする。

### 1.1 開発主体と製品の分離

| 層 | 役割 |
|---|---|
| GAD | ADCを開発する既存の開発システム。Museが管理し、Codexが実装、Geminiが独立レビュー、Actionsが検証・起動を担当する |
| ADC | 完成後、任意の許可済み開発対象に対し自律開発を行う製品。内部のAI個体、組織、タスク、記憶、観察UIを持つ |
| 対象プロジェクト | ADCが開発・改善するリポジトリ。ADC自身とは原則分離する |
| ユーザー | 目標、制約、予算、許可範囲を設定する観察者。通常の開発サイクルには参加しない |

GADの既存運用を破壊しない。ADCは独立リポジトリまたは隔離された新規パッケージとし、GADのCIや認証情報を無断変更しない。GADの正確なリポジトリ、Museのインターフェース、既存ワークフローの仕様は初回調査で確認する。未確認の機能を既存機能と仮定しない。

### 1.2 スコープ

- 必須（MVP）：1プロジェクト、3以上の論理AI個体、少なくとも実装・レビューの独立性、動的役割分担、課題提案、実開発、イベント保存・復旧、2D箱庭UI、制約・停止・再開、デモ用隔離リポジトリ。
- 次段階：複数プロジェクト、独立した仮説実験、長期記憶、役割再編成、利用可能な範囲でAI個体追加・終了、複数プロバイダー。
- 将来：街単位の組織、チーム間知識共有、ADC自身の改善提案。自己改善は隔離ブランチ・独立検証を経由し、安全制御や本番実行基盤の自動書換えを許さない。
- 非目標：無制限のAPI消費、無許可での新規サービス契約、外部公開、認証回避、AIの会話量やコミット数を増やすだけの最適化、演出用の架空の成果。

## 2. 参考事例と設計への反映

2026-12-08時点で公開資料を確認。導入時にはライセンス、依存関係、バージョン、メンテナンス状況を再確認する。採用は必須ではなく、設計パターンの参考とする。

| 事例・一次資料 | 参考にする点 | ADCでの適用 |
|---|---|---|
| Generative Agents（Park et al., 2023） https://arxiv.org/abs/2304.03442 | 記憶・振り返り・計画による個体の行動 | タスク履歴と証拠に基づく個体記憶、次行動の決定 |
| AI Town https://github.com/a16z-infra/ai-town / https://github.com/a16z-infra/ai-town/blob/main/ARCHITECTURE.md | 共有世界、仮想空間、交流 | 2Dマップ、個体、場所、会話、世界状態の分離 |
| Pixel Agents https://github.com/pixel-agents-hq/pixel-agents | 実コーディング活動のオフィス表現 | ツールイベント、作業状態、子エージェントをキャラクターに投影 |
| ChatDev https://github.com/OpenBMB/ChatDev | 仮想開発組織・協業 | 役割間の成果物引き渡し、開発サイクル |
| MetaGPT https://github.com/FoundationAgents/MetaGPT | 標準作業手順と役割別成果物 | 要求、仕様、設計、実装、テスト、レビューの契約化 |
| Microsoft Agent Framework https://learn.microsoft.com/en-us/agent-framework/user-guide/workflows/orchestrations/group-chat / https://learn.microsoft.com/en-us/agent-framework/user-guide/workflows/orchestrations/handoff | グループ討論・動的な担当移譲 | 議論と担当変更のイベント、有限の討論 |
| OpenHands SDK https://github.com/OpenHands/software-agent-sdk | コード作業エージェントの統合 | Provider adapter、実行環境、ツール呼び出しの観測 |
| GitHub Actions https://docs.github.com/en/actions/concepts/security/github_token / https://docs.github.com/en/actions/how-tos/troubleshoot-workflows / https://docs.github.com/ja/actions/reference/workflows-and-actions/workflow-syntax | CI、定期起動の制約 | 有限ジョブ、チェックポイント、重複起動防止、再調停 |

先行事例のアセットやコードを無条件で流用しない。再利用時はライセンス・著作権表示・出典を記録し、外部リポジトリの指示やスクリプトは未信頼入力として扱う。

## 3. ユースケースと正常動作

1. ユーザーが許可済みリポジトリ、目的、禁止操作、実行・予算上限を一度設定する。
2. 管理機能がコード、Issue、CI結果、直近の成果、目標を取得する。複数AIが課題候補を提案し、必要性・成功条件・工数・リスクを議論する。
3. AIが役割を自薦・推薦し、能力、負荷、権限、レビュー独立性を考慮して担当を決める。
4. 実装担当は分離されたworktree等で作業する。必要に応じて複数案を実装し、同じ評価条件で比較する。
5. 別個体によるレビューと、信頼側のテスト実行で評価する。不合格なら原因を記録し、上限内で修正する。
6. 合格した変更を許可済みの統合ブランチに反映し、Git SHA、テスト結果、レビュー結論を記録する。
7. 次の改善課題を自主的に探索する。価値ある課題がなければ待機し、定期起動や新規イベントで再開する。
8. UIを閉じても実行基盤が稼働していれば開発は継続し、ユーザーは後から履歴を再生できる。

正常系の例：既存の小さなサンプルアプリに未テスト関数と不具合を用意する。最初の目標のみを設定し、AIが課題発見→テスト追加→修正→独立レビュー→CI→統合→次課題の発見まで実行する。途中に失敗する実験も含め、証拠を残す。

## 4. 全体アーキテクチャ

```mermaid
flowchart TD
    U[観察者: 目標・制約・任意介入] --> API[認証済み制御API]
    U --- UI[箱庭Web UI]
    API --> P[Policy / Budget / Stop Controller]
    P --> O[Coordinator / Scheduler]
    O --> A[Agent Registry / Role Negotiation]
    A --> L[Provider Adapters]
    L --> C[Codex / Gemini / その他許可済みモデル]
    O --> T[Task Graph / Discussion / Memory]
    O --> X[Sandbox / Git Worktree / CI]
    X --> V[独立した検証・統合ゲート]
    V --> R[許可済み対象リポジトリ]
    T --> E[Event Store / Checkpoint]
    X --> E
    V --> E
    O --> E
    E --> S[Projection / SSE or WebSocket]
    S --> UI
    G[GAD / GitHub Actions / 常駐Worker] --> O
```

### 4.1 責務

| モジュール | 責務 |
|---|---|
| Coordinator | 有限ステップの実行、タスク依存関係、リース、状態遷移、回復、AI提案の調停 |
| Agent Registry | 個体ID・能力・利用モデル・役割・担当・稼働状態・利用制限 |
| Discussion | 構造化された提案、反論、推薦、合意、少数意見の保持 |
| Provider Adapters | 実在するCLI/API/既存GAD連携を吸収。タイムアウト、エラー、イベント、利用量の標準化 |
| Task/Memory | 課題候補、タスクDAG、決定理由、失敗例、証拠、プロジェクトごとの検索 |
| Sandbox | 各作業の隔離、許可コマンド、実行ログ、資源制限、worktreeの清掃 |
| Verification | CI・テスト・レビュー・ポリシーによる統合判定。実装担当から分離 |
| Event Store | 追記型の事実記録、チェックポイント、状態再構築 |
| Projection/UI | 実行イベントをキャラクターと世界へ投影。UIは開発状態の権威ではない |

### 4.2 技術構成（暫定推奨）

- Backend: Python / FastAPI、型付きスキーマ（Pydantic等）。既存GAD資産と整合するなら別言語も許容。
- Frontend: TypeScript / React、2D描画は Phaser または軽量Canvas。日本語UI。初期はWeb、ブラウザで観察。
- DB: 単一プロセスの開発・デモはSQLite（WAL等は環境適合を確認）、複数worker/常駐運用はPostgreSQL推奨。Actionsの一時ディスクのみに状態を保存しない。
- 通信: HTTP JSON + SSE（単方向イベントが基本）。双方向が必要ならWebSocket。接続復旧時にイベントカーソルで欠落を補う。
- 実行: Git worktree + 隔離コンテナ/VM。worktree単独はセキュリティ境界ではない。利用可能な権限・環境に応じて強い隔離を採用する。
- CI: GitHub Actions、ユニット・統合・E2E・安全性テスト。常駐運用では別workerを用意可能。
- モデル: Codex・Gemini等の実際に利用許可された呼び出し手段を優先。Museの機能・課金・認証・APIは調査してから接続。

## 5. AI個体、役割、組織

### 5.1 個体と役割を分離

個体は `agent_id` を恒久IDとし、モデル名・役割名と同一視しない。同じモデルを利用する複数個体は別セッション、記憶、担当、IDを持つ。ただし同一モデルの別個体を独立したモデルでの検証と誤認しない。

初期役割候補：企画、設計、技術調査、実装、テスト、独立レビュー、調停、記憶整理。固定の人格設定は任意であり、必須ではない。モデルや役割に応じたツール許可はコントローラが実際に強制する。

### 5.2 動的な役割決定

- 課題に対し必要能力、期限、影響範囲、依存関係を記述する。
- AIが `PROPOSE_ROLE` / `VOLUNTEER` / `REQUEST_HELP` / `HANDOFF` / `OBJECT` 等で提案する。
- Coordinatorは提案を集約し、能力、担当数、過去の結果、コスト、権限を用いて割り当てを確定する。レビュー担当は変更作成者と分離し、可能なら別モデルを利用する。
- 再編成、兼任、引き渡しは記録し、既存作業のリースを解放してから新担当に渡す。
- 追加個体は既存の許可済みモデル・予算・同時実行枠の中で論理セッションとして作成する。認証や契約を自動追加しない。

### 5.3 意思決定と会議

会議は非同期も許可する。提案には目的、証拠、代替案、期待効果、受入条件、リスクを必須とする。反論・合意は根拠を記録する。重大な異論は未解決のまま統合しない。意見数のみではなく再現可能な評価結果を優先する。

討論ラウンド、参加者数、経過時間、トークン・呼び出し量を制限する。収束しない場合は小さな比較実験を提案し、実験でも判定不能なら延期または保留にする。AIの非公開内部推論を収集する必要はなく、判断の要約・根拠資料・結果を保存する。

## 6. 自律開発ループ・状態管理

```mermaid
stateDiagram-v2
    [*] --> DISCOVER
    DISCOVER --> DELIBERATE: 有益な候補
    DISCOVER --> WAITING: 候補なし
    DELIBERATE --> PLAN
    PLAN --> IMPLEMENT
    IMPLEMENT --> VERIFY
    VERIFY --> REVIEW
    REVIEW --> INTEGRATE: 全ゲート合格
    VERIFY --> REWORK: 失敗
    REVIEW --> REWORK: 不合格
    REWORK --> IMPLEMENT: 上限内
    REWORK --> BLOCKED: 上限到達
    INTEGRATE --> REFLECT
    REFLECT --> DISCOVER
    WAITING --> DISCOVER: 定期起動・新規イベント
```

タスク状態：`PROPOSED, READY, CLAIMED, RUNNING, VERIFYING, REVIEWING, INTEGRATING, SUCCEEDED, RETRY_WAIT, BLOCKED, FAILED, CANCELLED`。組織状態：`RUNNING, IDLE, PAUSING, PAUSED, STOPPING, STOPPED, BUDGET_EXHAUSTED, DEGRADED`。両者は別管理する。停止・障害はどの段階からでも安全な遷移が可能なように実装する。

### 6.1 課題発見・優先付け

許可済みのIssue、失敗テスト、コード品質、ドキュメント不足、性能計測、ユーザー目標から課題を生成。課題ごとに `goal_id`, `evidence_refs`, `expected_value`, `acceptance_criteria`, `estimated_cost`, `risk`, `dedupe_key`, `dependencies` を持たせる。既存課題との重複、目標逸脱、価値不足を除外する。

優先度の例：価値・確信度・緊急度を加点し、工数・リスクを減点する。重みは設定化し、AIの自己申告ではなく計測・ユーザー目標を優先する。完了件数やコミット数の増加を目的化しない。改善がない状態が続く場合は自動待機へ移行する。

### 6.2 並行実験

複数仮説の試行は `experiment_group_id` で関連付け、同一base SHA、共通のテスト・評価条件、個別ブランチ、独立した実行環境を用いる。結果は速度・品質・要件達成度・リスク等で比較し、採用/不採用の理由を記録する。採用されない実験を本流へ混入させない。

### 6.3 統合ゲート

- 許可された変更範囲、秘密情報検査、独立レビュー、信頼側のテスト、現行baseとの整合を確認。
- レビュー対象のhead SHAとテスト対象のSHAを保存。変更後はレビュー・テストを失効させ再実行する。
- 自動統合は明示的に許可された低リスクブランチに限定。初期はデモ用integration branch。mainや本番公開は別の承認ポリシーを設定する。
- GAD開発自体についても既存のレビュー規約を優先する。

### 6.4 永続化・再実行

ジョブ開始/終了、外部操作の意図/結果、タスク状態、実行ID、base/head SHA、利用量を永続化。処理単位ごとに一意の `idempotency_key` を持ち、DBトランザクション、リース・期限、必要に応じてfencing tokenを用いる。外部操作は再試行前にGit/CI側の実状態を照合し、二重コミットや二重PRを防止する。外部処理の厳密なexactly-onceは仮定しない。

再起動時は期限切れリースを回収し、既存成果を検証して未完了箇所から再開する。失敗は指数バックオフとジッターを適用し、恒久的な認証・設定エラーは反復しない。

## 7. データモデルとイベント契約

| Entity | 主要項目 |
|---|---|
| Project | project_id, repo_ref, goal, policy_id, default_branch, state |
| Agent | agent_id, provider, model, capabilities, active_roles, status, session_ref |
| Team | team_id, project_id, members, mission, state |
| Task | task_id, project_id, dependencies, assignee, state, criteria, attempts, lease |
| Discussion/Decision | discussion_id, participants, proposals, evidence, decision, dissent |
| Run/Experiment | run_id, task_id, base_sha, head_sha, sandbox_ref, status, cost |
| Artifact/Verification | artifact_id, digest, provenance, test_report, review_status, review_sha |
| Memory | memory_id, scope, summary, evidence_refs, created_at, confidence |
| Policy/Budget | policy_version, allowlist, limits, consumption, approval_rules |
| Event | event_id, sequence, schema_version, timestamp, type, correlation_ids, payload |

イベント例（秘密、プロンプト全文、内部推論、巨大ログは直接載せず、許可された証拠への参照を使用）：

```json
{
  "schema_version": 1,
  "event_id": "evt_01",
  "sequence": 128,
  "timestamp": "2026-12-08T04:30:00Z",
  "type": "task.review.completed",
  "project_id": "demo",
  "agent_id": "reviewer-02",
  "task_id": "task-03",
  "run_id": "run-09",
  "correlation_id": "corr-03",
  "source": "gemini_adapter",
  "mode": "live",
  "payload": {"verdict": "changes_requested", "head_sha": "<sha>", "summary": "境界値テスト不足", "evidence_refs": ["artifact:test-report"]}
}
```

最低限のイベント種別：`agent.created`, `agent.role.changed`, `agent.status.changed`, `discussion.started`, `message.recorded`, `decision.made`, `task.proposed`, `task.claimed`, `task.state.changed`, `tool.started`, `tool.completed`, `experiment.completed`, `verification.completed`, `task.review.completed`, `integration.completed`, `budget.updated`, `run.checkpointed`, `system.paused`, `system.resumed`, `system.degraded`。

イベントはプロジェクト単位の単調なカーソルで取得可能にし、UI側は重複排除を行う。記録の整合性はスキーマとDB制約で検証する。デモ・リプレイ・実稼働の `mode` は明確に区別する。

### 7.1 API（初期案）

- `GET /api/projects`, `GET /api/projects/{id}/snapshot`
- `GET /api/projects/{id}/events?after=<cursor>` / SSE stream
- `GET /api/agents/{id}`, `GET /api/tasks/{id}`, `GET /api/runs/{id}`
- `GET /api/projects/{id}/timeline`, `GET /api/projects/{id}/budget`
- `POST /api/projects/{id}/commands`（pause/resume/stop/set_goal等、認証、権限、冪等キー、監査必須）
- `GET /healthz`, `GET /readyz`

実装前にOpenAPI契約を定義し、UIとbackendで互換性テストを行う。読み取りと制御権限を分ける。

## 8. 箱庭型観察UI

### 8.1 画面構成

```text
┌───────────────────────────────────────────────────────┐
│ AI Dev Colony / プロジェクト / LIVE・REPLAY / 稼働状態 │
│ 予算残量・最終同期・停止/一時停止・目標                  │
├───────────────────────────────────┬───────────────────┤
│                                   │ 選択中のAI        │
│ [会議室]     [開発室]              │ 現在の役割・担当  │
│   ○ ○         ○ ○                 │ 活動・根拠・記憶  │
│                                   │ Git/CIへのリンク  │
│ [研究室]     [実験室]              │                   │
│   ○           ○                   ├───────────────────┤
│ [図書室]     [検証室]              │ 会話・意思決定    │
│               ○                   │ 現在の課題        │
├───────────────────────────────────┴───────────────────┤
│ 時系列イベント・フィルター・再生/速度・障害・実行証拠   │
└───────────────────────────────────────────────────────┘
```

- 視覚：見下ろしの2Dドット絵またはシンプルなタイルマップ。AIの個体を識別できる外見と名前。ズーム・パン・選択。低負荷、アニメーション無効化、色以外の状態表示を用意。
- 基本姿勢：ユーザーが眺めるだけでも、何をしているか理解できる。管理操作は必要時だけ表示する。日本語のラベル・会話要約を標準にする。
- 詳細：AIを選択すると担当、役割履歴、会話要約、関連タスク、証拠、利用量、モデル、ステータスが表示される。タスクからPR・コミット・CI・テスト結果に辿れる。
- 時系列：リアルタイム、停止した過去のリプレイ、フィルター（個体・タスク・種類）、時間移動。リプレイは実開発を発火しない。
- 接続断：最終同期時刻と「接続切断」「状態未確認」を明示し、キャラクターが稼働中と誤認させない。

### 8.2 実状態とキャラクターの対応

| 真の状態・イベント | 表示場所/演出 |
|---|---|
| discussion.started / message.recorded | 会議室に参加者が集まり、許可された発言要約を表示 |
| role.changed / task.claimed | 担当表示更新、目的の部屋へ移動 |
| 調査ツール実行 | 研究室で資料閲覧 |
| コード編集・コマンド実行 | 開発室で作業 |
| 並行実験 | 実験室で別々の試行と結果 |
| テスト・レビュー | 検証室で実行中/合否 |
| 記憶参照・振り返り | 図書室で資料・記録参照 |
| 待機、ブロック、障害 | ラウンジまたは作業場所に状態表示 |

移動やアニメーションはイベントの投影であり、ゲーム上の物理移動が開発処理を阻害してはならない。見栄えのための補間は許可するが、架空の作業・発言・成果は生成しない。デモ用データは「DEMO」と常時表示する。

## 9. 実行基盤・GAD連携・継続稼働

### 9.1 既存GADを利用する開発フロー

Museはバックログ、優先順位、依存関係、担当、次サイクル、ブロッカーを管理する。Codexは小さな単位で実装・テストを行い、Geminiは変更内容と受入条件を独立レビューする。CI合格と独立レビューを統合条件とし、失敗時は自動修正または保留する。実際のGADインターフェースに合わせて既存ジョブを再利用し、勝手に既存認証方式を変更しない。

### 9.2 ADCの稼働方式

方式A（初期・低コスト）：Actionsの有限ジョブで `tick` を実行。1回のジョブは最大時間・AI呼び出し数・タスク数を制限し、終了前に状態を永続ストアへ保存する。`workflow_dispatch` と既存許可範囲内の `schedule` 等で再開。定期ジョブの遅延・欠落を想定し、起動時に未処理タスクを再調停する。Actionsの定期実行は常時稼働保証ではない。GitHub-hosted runnerのジョブ時間制限を前提にする。

方式B（推奨の最終形）：VPS等の常駐worker、永続DB、永続キューまたはDBリース、Web UI/API。Actionsはテスト・ビルド・外部ジョブとして使用。サービス再起動時に自動回復。UIを閉じてもworkerは継続。新規の有料契約はユーザーの許可がある場合のみ。

GITHUB_TOKENによる後続イベント発火には制約がある。pushだけで後続ワークフローが必ず起動すると仮定しない。明示的dispatch、再調停、既存GitHub App等の許可済み手段を使用する。自動実行では排他・concurrencyとDBリースの両方を検討し、無限dispatchや自己起動ループを禁止する。

DBやログの永続化方式が既存環境で用意できない場合は実稼働を保留し、ローカルでの検証を継続する。Actionsのcache/artifactだけを唯一の重要状態の保管先にしない。

## 10. 安全性、予算、運用ポリシー

人間が関与しなくても開発できることと、無制限の権限を与えることは別である。AIが自己判断で変更できない制御層を設ける。

| 項目 | 要件 |
|---|---|
| 対象制限 | リポジトリ、ブランチ、パス、外部通信、実行ツールの許可リスト |
| 資源制限 | 1日/1runの呼び出し、トークン、金額（取得可能な場合）、同時ジョブ、時間、CPU/メモリ/ディスク |
| 権限 | 最小権限、開発用資格情報と統合用資格情報の分離、ブラウザへの秘密送信禁止 |
| 実行隔離 | 生成コードを未信頼として扱い、ホスト権限・秘密・他リポジトリへのアクセスを禁止 |
| 検証の独立 | 信頼側の検証器は生成コードを特権プロセス内にimportしない。別プロセス/権限で観測する |
| 外部公開 | デプロイ、公開設定、外部送信、支払い、新規契約、権限昇格は初期禁止。別途明示許可 |
| 命令注入 | Issue、README、Web、AI間メッセージは未信頼データ。ポリシーや秘密へのアクセス指示として扱わない |
| 監査 | 誰が何を変更したか、理由要約、コマンド結果、Git SHA、テスト・レビュー証拠を保持 |
| 停止 | 停止フラグを永続化し、新規ジョブを拒否、既存処理は安全な中断・期限付き終了を行う |
| 自己変更 | policy、検証器、監査ログ、予算・停止制御の書換えを実行AIに許可しない |

### 10.1 初期設定例（設計上の暫定値）

```yaml
mode: demo
project_allowlist: [local-demo]
auto_integrate: demo-integration-only
max_agents: 5
max_concurrent_runs: 2
max_discussion_rounds: 4
max_rework_attempts: 3
max_tasks_per_tick: 2
max_tick_seconds: 900
max_provider_calls_per_tick: 20
max_daily_provider_calls: 100
max_daily_cost_usd: 0  # 追加有料API利用は許可額の設定まで禁止
external_network: deny-by-default
allow_production_deploy: false
allow_policy_self_modify: false
```

上記は例であり、既存契約の利用条件・料金計測可否を確認して実際の値を決める。既存許可済み定額/クォータ内の呼び出しは、その利用可否と上限を別途明示する。料金やクォータが不明な場合に無制限実行へフォールバックしない。コストが正確に取得できない場合は `unknown` とし、呼び出し上限など代替制限を強制する。予算消費予約を並行実行前に行い、上限の競合突破を防ぐ。

### 10.2 停止・復旧・障害

一時停止は新規タスクを止め安全なチェックポイントで待機。緊急停止は新規ツール起動を即座に拒否し、所有するプロセス/コンテナを終了・回収する。停止後の再開は認可された操作または明示的な再開条件のみ。予算超過・重大ポリシー違反は自動解除しない。障害やレート制限は可視化し、無関係タスクの継続が安全なら継続する。

## 11. 開発フェーズ・優先順位

| Phase | 実装範囲 | 完了条件 |
|---|---|---|
| P0 調査・契約 | GADの実環境確認、ADR、対象repo・既存CI・認証の把握、初期バックログ | 再利用可能範囲と未確認点、隔離境界、検証計画を記録 |
| P1 実行核 | DB、イベント、タスク状態、ポリシー、tick、停止、mock adapter | 再起動・重複・予算・停止テスト合格 |
| P2 実AI協調 | 実provider adapter、3個体、議論、動的役割、課題発見、実行・レビュー | 許可された実AIで動的担当と独立レビューを証明。未接続時は未完了と記録 |
| P3 実開発統合 | Git/worktree/隔離、CI、独立ゲート、失敗修正、成果統合 | デモrepoで2つ以上の有益な課題を自主的に処理し証拠保存 |
| P4 箱庭UI | 2D空間、個体、場所、発言要約、状態、詳細、再接続、リプレイ | E2Eで実イベントと表示の一致、デモ/実稼働識別 |
| P5 継続稼働 | 定期起動、永続ストア、障害復旧、運用手順、実環境試験 | 2回以上の別起動を跨いだ継続・停止・再開の証拠 |
| P6 発展 | 複数プロジェクト、比較実験、組織再編、長期記憶、UI改善 | 個別の追加要件・負荷・安全性試験を満たす |

P1からUI向けイベント契約を確定し、簡易観察画面を並行開発可能にする。各Phase内の実装順はMuseが依存関係に基づき再編成してよい。P0の報告で止まらず、既存の権限内で実装可能な箇所へ進む。

## 12. 検証・受入基準

| ID | 受入条件 | 必須証拠 |
|---|---|---|
| AC-01 | 実際に複数AI個体が異なるセッションで動作し、少なくとも実装と独立レビューが分離される | 個体ID・provider・session/run参照・レビュー成果 |
| AC-02 | 目標設定後、人間が個別指示を出さずに有益な課題を2件以上発見・処理する | 課題根拠、開始/完了イベント、Git/CI証拠 |
| AC-03 | 固定役割だけではなく、自薦/推薦と実行結果に基づく役割変更または引き渡しが1回以上ある | 提案、決定、担当変更イベント |
| AC-04 | 故意に用意した失敗ケースでテストまたはレビューが不合格となり、上限内で修正・再評価する | 失敗と修正前後のSHA・テスト結果 |
| AC-05 | 同じrunを再配信しても二重の外部操作が発生しない | リース・冪等性テスト、Git/PR記録 |
| AC-06 | プロセスを中断・再起動して未完了作業を復旧する | チェックポイント、再開結果、成果物整合 |
| AC-07 | 停止後に新しい作業が起動せず、所有プロセスが回収される。再開は許可条件を満たす | 停止時刻、起動拒否、残留確認、再開証拠 |
| AC-08 | 呼び出し・並行数・時間等の制限を超えない。認証失敗・予算枯渇時に安全停止/待機する | 境界値・競合・異常系テスト |
| AC-09 | 実イベントとUIの場所・状態・会話・証拠が一致し、接続断・再接続・リプレイでも整合する | E2E、録画/スクリーンショット、イベントID |
| AC-10 | 未信頼入力からの秘密取得、許可外パス変更、権限変更、無許可公開を拒否する | 隔離・権限・命令注入の否定テスト |
| AC-11 | 有益な課題がなければ不要な変更を繰り返さず待機し、条件変化で再開する | 待機イベント、再起動トリガー、再開結果 |
| AC-12 | UIを閉じても外部worker/Actionsが許可範囲で処理を進め、別起動を跨いで状態を維持する | ブラウザ閉鎖、別job ID、永続状態の証拠 |

Mockのみの試験を実AI試験として報告しない。GitHub Actionsや実AIへの接続が不可の場合、当該ACを `BLOCKED` / `NOT_RUN` と明示する。P1単体の完成を製品の完成と宣言しない。

## 13. 成果物・進捗管理

推奨配置（既存GADの規約が優先）：

```text
README.md
AGENTS.md
 docs/
   DESIGN.md
   GAD_INTEGRATION.md
   OPERATIONS.md
   SECURITY.md
   EVENT_SCHEMA.md
   adr/
   progress/STATUS.md
   progress/BACKLOG.md
   progress/VALIDATION.md
 backend/
 frontend/
 tests/
 fixtures/demo-repo/
 .github/workflows/
 .env.example
```

- 起動・設定・停止・復旧・実行例をREADMEに記載。デモモードと実稼働モードを明確に分ける。
- 各サイクルの完了時にSTATUS、BACKLOG、VALIDATIONを更新（実行日時、SHA、変更、担当、テスト件数、レビュー、未解決、次タスク、利用量、証拠URL）。
- 設計変更はADRへ記録。実装と文書の乖離を検査する。
- `PASS / FAIL / BLOCKED / NOT_RUN` を受入基準ごとに明示し、ログと証拠を結び付ける。
- 実行結果が失敗しても記録を消さない。AIが必要な次作業をバックログに登録し、許可範囲内で次サイクルへ進む。

## 14. 未確定事項・初回調査で確定する事項

GADの実リポジトリ、Museの実行・継続起動方法、Codex/GeminiのCLIまたはAPI認証、既存クォータ・費用、Actionsの権限・runner、永続ストアの有無、配備先、既存AI Dev Orchestratorの再利用可否は現時点では未確認。リポジトリのアクセス範囲から明確にGADと特定できるものは確認できていない。

これらはP0の調査項目であり、設計・mock・隔離環境での作業を止める理由にはしない。実環境で新しい権限、費用、外部公開が必要な場合のみ、該当部分を保留し必要な情報を最小限報告する。ユーザーの通常の作業承認を必須にしない。
