# P5 出口の証拠パック（Issue #54）

2026-12-09 17:42〜17:44 JST、Codex Cloud の Linux で ADC コミット
`1b86698d042fc87cdabc483c25c7be8782d29eca`（Issue #49〜#53 のマージ後）を使用した。
[設計書 §11](../../../DESIGN.md#11-開発フェーズ優先順位) の継続・停止・再開を、
UI を起動せず、独立したプロセスと一時 bare リポジトリの `adc-state` で実測した。
JSON の時刻は UTC、state の SHA は検証用リポジトリ内の識別子。
継続・復旧と停止・再開はそれぞれ別の state 履歴。

## 継続・停止・再開

| 履歴 | 実行と照合結果 |
| --- | --- |
| [継続・復旧](local-recovery.json) | 初回 tick の checkpoint 1 を保存後、初期 DB を削除。Git アーカイブを生成する検証用ワーカーは RUNNING と checkpoint 6 を保存し、成果物の公開前に SIGKILL（終了コード −9）。別 PID が期限切れリースを回収（sequence 7）、fencing 世代 2 で再取得（9）、元の Git SHA からアーカイブを再生成して期待 SHA-256 と照合（12）、一度公開して SUCCEEDED（16）。復旧時の checkpoint 17 と最終 tick の 18 は既存イベントを保持。SQLite 整合性検査と全イベント再生との一致を確認した。 |
| [停止・再開](local-stop-resume.json) | 異なる PID の 2 回の空 tick は WAITING（sequence 1、2）。課題投入（3）後の手動 tick が課題を取得（6）。別起動の明示停止は 17:42:09 JST（13）。停止中に投入した課題は、次の 2 回の tick（16、17）でも READY、試行 0、リースなし。別プロセスの取得・予約も拒否された。17:42:11 JST の明示再開（18）後の tick が課題を 1 回だけ取得（20）。 |
| [受付制限と失敗後の再配信](local-admission.json) | 実 live CLI をキー未設定で起動。失敗後に同じ配信 ID、DB、証拠ディレクトリで起動すると `delivery_incomplete`。イベント列、Git refs、到達可能コミット列が一致。tick の呼び出し上限を 8 にした別ケースでは、初回も再配信も `calls per tick limit reached` で待機し、Git とイベントへの追加は 0。 |

停止・再開の tick は、未シード課題の状態遷移を使った。デモモードのイベントを含むが、
mock adapter の実行結果は含まれない。課題の SUCCEEDED は状態遷移の観測結果。
検証スクリプト自身が所有する Git 子プロセスの回収は JSON の `owned_process` を参照。
live CLI は実アダプターの資格情報検査で終了した結果と、実ストアの上限判定で待機した結果を記録した。

## AC の判定根拠

| AC | 判定 | 観測範囲と残る確認 |
| --- | --- | --- |
| AC-05 | NOT_RUN | [失敗後の再配信](local-admission.json)でイベントと Git に二重の操作がないことを確認。実 Gemini API で成功した run の再配信と provider・統合記録の照合が未実施。 |
| AC-06 | PASS | [継続・復旧](local-recovery.json)で中断後のリース回収、旧世代の更新拒否、成果物の SHA-256 一致、再起動後の状態保持を実測。 |
| AC-07 | NOT_RUN | [停止・再開](local-stop-resume.json)で別起動での受付拒否、明示再開を確認。製品側が所有する実行中プロセスの停止・回収は未検証。 |
| AC-08 | PASS | [受付制限](local-admission.json)で呼び出し上限と資格情報欠落時の安全な打ち切りを再確認。日次・並行・期限、実ファイルロックでのタイムアウトは [P5-05 の制限実測](../../VALIDATION.md#ac-08--制限と安全停止) を参照。判定はローカル制御の範囲。 |
| AC-11 | NOT_RUN | [停止・再開](local-stop-resume.json)で空キューの待機と、課題投入後の手動 tick による取得を確認。実 Actions の再起動トリガーと有益な作業の成果は未検証。 |
| AC-12 | NOT_RUN | [継続・復旧](local-recovery.json)と[停止・再開](local-stop-resume.json)で、別プロセス間での保存・復元を確認。実 Actions の別 job ID と UI を閉じた状態での継続は未検証。 |

## 再現と追加採取

リポジトリルートで Linux、Git、Python 3.12 と `tests/requirements.txt` の依存関係を用意する。
次のコマンドはローカルの一時 state のみを使用する。

```sh
env -u GEMINI_API_KEY python -m docs.ci.verify_tick_recovery > local-recovery.json
env -u GEMINI_API_KEY python -m docs.ci.verify_stop_resume > local-stop-resume.json
env -u GEMINI_API_KEY python -m pytest -q tests/test_discovery.py \
  -k 'redelivery_after_live_authentication_failure or live_admission_waits_before_effects'
```

受付制限のスナップショットは上の pytest のケースと同じ実 CLI・ポリシーを使用し、
各起動後に SQLite の `events`（sequence、ID、type）、`git for-each-ref`、
`git rev-list --all` を照合した。回帰確認として `python -m pytest -q` は
416 件成功（Starlette の非推奨警告 1 件）。

[tick ワークフロー](../../../ci/tick.yml) の設置後、[運用手順](../../../OPERATIONS.md) に沿って、
UI を開いた時点の sequence、閉じた時刻、別々の Actions run/job の URL・ID・起動種別・終了結果、
各 job が取得・保存した state SHA と checkpoint を記録する。停止・明示再開を挟み、
イベント列の保持、停止中の取得・起動拒否、再開後の取得と成果、ジョブ終了時の回収を照合する。
実 Gemini API の成功 run の再配信は [P5-05 の再配信手順](../../VALIDATION.md#ac-05--再配信) に従う。
