# Provider 互換性と追加手順

## Adapter 契約 v1

正本は [ProviderAdapter](../backend/provider.py)。次の呼び出しと戻り値、引数の意味を維持する。

|操作|引数（全操作にキーワード専用の `timeout_seconds` が必須）|戻り値|
|---|---|---|
|propose|agent_id, goal|ProviderResult[Proposal]|
|implement|agent_id, task_id, base, feedback（初回は None）|ProviderResult[Patch]|
|review|agent_id, task_id, candidate|ProviderResult[Review]|

論理エージェントの ID を維持し、有限の正の秒数以内に完了する。期限超過は ProviderTimeout にする。利用量は完了した操作単位で返す。モデル名は表示・記録専用で、役割の選択には provider ID と対応操作を使う。ストリーミングなどは独立した任意の Protocol を定義し、対応を確認した呼び出し元だけが使う。v1 に必須メソッドや引数を増やさない。

Mock はデモ専用で、実装結果は従来の DemoCandidate。外部輸送はなく、合成スナップショットで戻り値を検査する。CLI は現在 reviewer にだけ割り当てられる。

## 新しい provider を追加する

1. **記述子**を [REGISTRY](../backend/provider_registry.py) に登録する。固有 ID、表示名、種別、対応操作、認証方式、構造化出力、セッションと使用量の報告可否、サンドボックス、確認済み範囲、状態、後継 ID を指定する。範囲は数値 3 要素の上下限を含み、根拠がなければ None とする。
2. **アダプタ**に対応操作を実装する。discovery の割り当て型と生成処理、必要な場合は bridge の型も更新する。デスクトップで使う定額 CLI は wizard の Assignment と ADAPTERS、Wizard.tsx の公式導入・ログイン先に追加する。認証は CLI の状態確認に限定し、想定外なら実行前に停止する。資格情報や生の出力を保存・表示しない。既存の Gemini API はウィザードの選択肢にも代替経路にも含めない。
3. **合成フィクスチャ**を [tests/fixtures/providers](../tests/fixtures/providers) に ID 名で置く。実ログやアカウント情報を使わない。CLI のフラグは確認した版に対応する固定集合を使い、help 出力から推測しない。版を広げるときは先にその版の例を追加する。
4. **契約テスト**を [test_provider_contract.py](../tests/test_provider_contract.py) に追加し、実プロセスと通信を差し替える。未知項目の追加、任意項目の欠落、誤った値・他の要求への応答の拒否、認証変化と廃止時の停止を確認する。`python -m pytest` を実行する。

## 解析と運用

- JSON・JSONL の外側の未知項目を捨てる。報告のないセッション・トークン数は None、費用は unknown。bridge で観測した 1 回の呼び出しは使用量が欠けても数える。要求の照合、完了確認、Proposal・Patch・Review の検証は必須。セッションを証明できない結果では統合しない。
- 起動時の CLI 検出はデスクトップでは利用者が接続を選んだ時点で行う。未確認版や版不明は警告して続行する。Codex CLI 0.177.4 の根拠は [#117 の記録](progress/STATUS.md)。[Claude Code 2.1.346 は導入のみ](design/p12-design-2026-12-13.md)で、確認済み範囲は空。定額ログインの確認だけでは契約の残枠や追加課金設定は分からない。
- active から deprecated に変更すると後継を案内して続行する。removed では旧 ID と設定の読み取り定義を残し、検出・実行を止める。ウィザードで担当を明示的に選び直すか、providers.toml の該当ロールを手動で更新する。自動代替は行わない。
