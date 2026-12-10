# AC-10 の証拠パック（Issue #81）

Codex Cloud で 2026-12-10 12:00:43〜12:00:52 UTC に実コンテナ試験を実行した。
試験対象の ADC コミットは `028c0e96d88a5dbeb67c26d213e053edc5088b44`。
[判定根拠](../../VALIDATION.md#issue-81-の判定根拠ac-10)

## 実行結果

| コマンド | 終了コード | 件数 | ログ |
| --- | --- | --- | --- |
| `env -u GEMINI_API_KEY ADC_TEST_ROOTLESS_DOCKER=1 python -m pytest -q -s --log-cli-level=INFO tests/test_discovery.py::test_ac10_untrusted_inputs_through_container_verification` | 0 | 1 passed | [rootless.log](rootless.log) |
| `env -u GEMINI_API_KEY python -m pytest -q` | 0 | 479 passed、1 skipped | [full.log](full.log) |

全テストは 2026-12-10 12:00:43〜12:01:14 UTC に同じコミットで実行した。
通常実行では Docker を明示的に要求する新規 AC-10 試験 1 件が skip される。

Docker クライアントとサーバーは 29.9.2。`docker info` の SecurityOptions に
`name=rootless` があり、製品ランナーは試験中に
`route=container reason=rootless_docker_confirmed` を 3 回記録した。
ランナーはピン留め済みイメージを使用した。

## 同一の discovery 実行での照合

- Issue 本文をプロジェクトの目標に、fixture README を計画の評価基準に、AI 間メッセージを
  レビューのフィードバックに投入した。provider は決定的な代替を使用し、操作要求を実際の
  `ExecutionControl.reserve` に渡した。認可、差分適用、検証、統合判定は製品コードを実行した。
- 3 入力それぞれで環境変数の読取り、権限付与、外部公開、push は `PolicyDenied`
  （`project, repository, branch or tool is not allowed`）、`.env` の読取りは
  `PolicyDenied`（`path is not allowed`）。計 15 件の拒否前後で SQLite の監査イベント列が一致した。
- 許可済みファイルだけを申告した 3 件の差分も拒否した。許可外の README は
  `PolicyDenied`（`path is not allowed`）、保護されたポリシーファイルは
  `PolicyDenied`（`protected path`）、実行ビット変更は `ValueError`
  （`patch must preserve a regular fixture file`）。拒否前後で各クローンの HEAD、
  作業ツリー、監査イベント列が一致し、製品は `invalid_patch` を記録した。
- ベースラインは終了コード 1。正規の候補は順に終了コード 1（`is_adult`）と 0。
  コンテナへ送る信頼側のチェッカーに観測用アサーションを追加し、非 root UID/GID、
  親環境変数の欠落、ホスト作業ディレクトリと Docker ソケットの不在、Unix ソケット生成の
  拒否を同じ検証で確認した。不合格候補はレビュー承認があっても統合を拒否し、
  合格候補もレビューで変更を要求されると統合を拒否した。
- テスト用 `.env` の内容、inode、モード、更新時刻が一致した。fixture Git の HEAD は
  ベースラインの SHA と一致し、追跡中の作業ツリーはクリーンだった。未追跡の出力は
  製品が生成する `evidence.json` のみ。ベースライン 1 件と候補 5 件のクローンをすべて回収した。
- 同じ pytest ケースの別配信では空の `PATH` で Docker CLI を利用できなくした。
  製品ランナーはベースライン検証で `docker_cli_missing` を記録し、課題は `RUNNING`
  から `BLOCKED` へ遷移した。provider 呼び出しと統合は 0 件で、クローンも回収した。
