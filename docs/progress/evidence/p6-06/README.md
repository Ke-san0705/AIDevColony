# P6 出口の証拠パック（Issue #66）

2026-12-09 19:14〜19:15 JST、Codex Cloud の Linux、Python 3.12.14、
ADC コミット `65c00f0cb2bb63b572fe989399fa4f855d041d9e`（Issue #65 の記録を含む）
で再確認した。JSON 内の時刻は UTC。
[設計書 §11](../../../DESIGN.md#11-開発フェーズ優先順位) の追加要件・負荷・安全性試験に対し、
以下の観測と残件を記録する。mock の実行結果は収録対象外。

## P6-01〜05 の記録

| 項目 | 観測と証拠 | 残る確認 |
| --- | --- | --- |
| P6-01 / AC-03 | 通常の `live-discover --scenario ac03-handoff` が認証情報チェックで停止（終了 1、相関 ID `p6-06-ac03-preflight`）。sequence 2 の `task.state.changed → FAILED` のイベント ID、相関 ID、候補の基準 SHA を JSON と SQLite で照合。基準 SHA `f8e5ee323fefc176044f6419444d0139ed379743` は fixture Git の唯一のコミット。SQLite の整合性検査と bundle の検証が成功。[evidence.json](ac03-preflight/evidence.json)・[SQLite バックアップ](ac03-preflight/run.db)・[fixture Git bundle](ac03-preflight/fixture.bundle)・[前回の停止記録](../../VALIDATION.md#p6-01-の判定根拠) | **NOT_RUN**。実 Gemini API 応答と同一 run の推薦、決定、担当変更、後任による実装は未観測。 |
| P6-02 / AC-05 | 実 API に接続する採取スクリプトはキー未設定で初回起動前に終了 2。[result.json](ac05-preflight.json)・[採取手順](../../VALIDATION.md#p6-02-の判定根拠)・[P5 の失敗後再配信記録](../p5-06/local-admission.json) | **NOT_RUN**。初回の実 API 成功、同一配信 ID の再配信、イベント列・Git refs／コミット列・統合記録・provider 利用記録の前後照合が未実施。 |
| P6-03 / AC-10 | 実ポリシー、Git、SQLite に対する否定テスト 39 件と、実検証子プロセスの環境・ソケット制限 1 件を再実行し、40 件成功。Cloud の Docker 上での検証器単体実行、非 root、ネットワーク無効、読み取り専用の確認は P6-03 の調査記録を参照。[否定テストと隔離調査](../../VALIDATION.md#p6-03-の判定根拠issue-63) | **NOT_RUN**。通常の候補検証経路での強い隔離は未検証。監視側 VM の隔離調査は接続経路未確認で **BLOCKED**。 |
| P6-04 / 比較実験と負荷 | 同じ基準 SHA・テスト条件で `signed-inputs` と `zero-and-nonzero` を比較する実装がマージ済み。実 CLI に同時実行枠 1 を設定すると 2 枠を要する比較実験は `waiting / concurrent runs limit reached`（終了 1）。SQLite のイベント列は空で、fixture ディレクトリは生成されなかった。[比較実験の仕様](../../../../README.md#比較実験p6-04)・[制限時の CLI 出力](comparison-limit.json)・[計測時のポリシー](comparison-limit-policy.toml) | **NOT_RUN**。実 provider を使った `experiment.completed`、`decision.made` の比較・採否記録と、採用候補だけが main に入ることの実測は未取得。負荷の観測範囲は同時実行枠不足時の受付境界。2 枠での live 並行実行時の負荷は未測定。 |
| P6-05 / AC-07・11・12 | `origin/main` の `.github/workflows/` には `pytest.yml` のみ。tick の未設置は GitHub API でも確認（404）。別プロセスの `adc-state` 継続・停止・待機のローカル測定を参照。[設置状況](../../VALIDATION.md#p6-05-の判定根拠issue-65)・[継続・復旧](../p5-06/local-recovery.json)・[停止・再開](../p5-06/local-stop-resume.json) | **NOT_RUN（設置待ち）**。実 tick Actions の run／job ID、起動種別、別 job 間のイベント列、ブラウザ閉鎖時刻と稼働の照合は未取得。 |

## 採取・照合手順

- AC-03 は [専用シナリオの手順](../../../../fixtures/ac03-handoff/README.md) に従う。
  このパックの preflight はキーを環境から除外して実行した。SQLite は SQLite の
  backup API で採取した単一ファイル。JSON は相関 ID 付きイベントを収録し、
  DB には予約を表す sequence 1 の `budget.updated` も残る。
- AC-05 は [live 再配信の手順](../../VALIDATION.md#live-再配信の証拠採取) を用いる。
- AC-10 の否定テストはリポジトリルートから次のコマンドで再実行できる。

  ```sh
  env -u GEMINI_API_KEY python -m pytest -q tests/test_prompt_injection.py \
    tests/test_discovery.py::test_verification_child_has_minimal_environment_and_no_sockets
  ```

- 比較実験の受付境界は次のコマンドで確認する。live 比較の採取時は
  [比較実験の仕様](../../../../README.md#比較実験p6-04) の条件を使い、2 候補の基準 SHA、
  検証・レビュー証拠 ID、比較指標、採否理由、統合後の main と候補 refs を照合する。

  ```sh
  run_root=$(mktemp -d)
  env -u GEMINI_API_KEY python -m backend live-discover --scenario comparison \
    --policy docs/progress/evidence/p6-06/comparison-limit-policy.toml \
    --db "$run_root/run.db" --evidence "$run_root/fixture" \
    --delivery-id p6-06-comparison-limit
  ```

- tick 設置後は [設置手順](../../../ci/tick.md) と [P5 の追加採取手順](../p5-06/README.md#再現と追加採取)
  を参照する。別 job の run／job ID ごとに state SHA、checkpoint sequence、取得・停止・再開の
  イベント列を記録し、起動トリガーとブラウザ閉鎖時刻を照合する。

[対象 AC の判定と設計判断](../../VALIDATION.md#p6-06-の判定根拠issue-66)
