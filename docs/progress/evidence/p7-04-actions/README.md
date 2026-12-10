# P7-04 再開の証拠パック（Issue #75）

2026-12-10 JST に実 Actions で採取した AC-07・AC-11・AC-12 の証拠を集約した。
AC の判定は [VALIDATION.md の P7-04 再開の判定根拠](../../VALIDATION.md#p7-04-再開の判定根拠issue-752026-12-10) に記録する。
DB 原本は監視側保管とし、ここには run／job ID、checkpoint 遷移、adc-state の
コミット SHA、DB 照合結果を記載する。mock やローカル実行のみの結果は収録しない。
operator の状態操作（課題投入・停止・再開）は GitHub API で `adc-state` に公開した
もので、課題の処理そのものはすべて実 Actions job が行った。

## 実行一覧（ADC tick、すべて workflow_dispatch・success）

| # | run ID | job ID | 開始 (UTC) | 内容 | checkpoint |
| --- | --- | --- | --- | --- | --- |
| 1 | [48475643305](https://github.com/Ke-san0705/AIDevColony/actions/runs/48475643305) | 148910409146 | 2026-12-10T04:55:44Z | 空キューで待機（WAITING・no_candidate、processed 0） | 24 |
| 2 | [48492957489](https://github.com/Ke-san0705/AIDevColony/actions/runs/48492957489) | 148968127726 | 2026-12-10T07:07:23Z | 投入した `new-task` を取得し SUCCEEDED（tick_id `ac1f5037-3b45-47fc-a202-78363b5e9239`） | 34 |
| 3 | [48493416299](https://github.com/Ke-san0705/AIDevColony/actions/runs/48493416299) | 148969670830 | 2026-12-10T07:10:41Z | STOPPED を維持（project_inactive、processed 0、tick_id `64ea93e7-d78a-43bb-b42a-1a6aa9873994`） | 38 |
| 4 | [48494142150](https://github.com/Ke-san0705/AIDevColony/actions/runs/48494142150) | 148972093276 | 2026-12-10T07:15:47Z | 明示再開後に `stopped-task` を取得し SUCCEEDED（tick_id `1c2e0941-5736-467b-a04f-888c57b65f3d`） | 47 |

## adc-state のコミット連鎖

`e0080114`（初期化）→ `41b77641`（run 1 の保存）→ `60160379`（operator：new-task 投入）
→ `0cbc7706`（run 2 の保存）→ `77bac40d`（operator：stop＋stopped-task 投入）
→ `736b4983`（run 3 の保存）→ `acd1dbce`（operator：resume）→ `72e286d7`（run 4 の保存）。
Actions の保存コミットはすべて `github-actions[bot]`、メッセージは `Save ADC tick state`。

## DB 照合結果

各ステップで GitHub の `adc-state` tip から `state.sqlite3` を抽出して照合した。
原本は監視側保管（`state-after-dispatch1/2/3.sqlite3`、`state-stopped-github.sqlite3`、
`state-resumed-github.sqlite3`）。最終 DB（tip `72e286d7`）の照合結果：

- `PRAGMA integrity_check` は ok
- イベント列は sequence 1〜47 で欠番なし。checkpoints 行は 23・24・34・38・47 で、
  いずれも対応する `run.checkpointed` イベントの位置と一致し、47 は最終イベント位置と一致
- `stopped-task` は SUCCEEDED・試行 1・リースなし。`task.claimed` は seq 41 の 1 回のみで、
  停止中の run 3 では取得されていない
- run 3 の追加イベントは seq 38 の `run.checkpointed` のみ（state DISCOVER・
  reason project_inactive・processed 0）。project は STOPPED を保持
- 再開は seq 39 の `system.resumed`（STOPPED→RUNNING、source local_operator）で、
  run 4 のイベント列 seq 40〜47 がログ JSON（processed 1、checkpoint_sequence 47）と一致

## AC ごとの照合

- **AC-07**：停止維持と明示再開は上記のとおり実 Actions で確認した。ただし
  「製品による稼働中の所有プロセス回収」は、tick 方式では各 job が使い捨てプロセスで、
  停止は `tick()`（`backend/tick.py`）が tick 境界で組織状態を評価して初めて効くため、
  稼働中プロセスを製品自身が回収する機構がなく実証手段もない。この一点が残るため
  全体は **NOT_RUN**。
- **AC-11**：待機は run 1（空キュー、WAITING・no_candidate、processed 0、checkpoint 24）、
  条件変化（new-task の投入、`60160379`）後の再開と完了は別の実 Actions job run 2
  （checkpoint 34、new-task = SUCCEEDED・試行 1・リースなし）で確認し **PASS**。
  tick は demo モード（mock adapter）だが、待機と条件変化による再開の挙動は実 Actions の
  別 job で実証した。有益な課題の実 provider による処理は AC-02 で PASS 済み。
- **AC-12**：証拠採取の一連で UI は一切起動していない。4 件の別 job が `adc-state` 経由で
  状態を引き継ぎ、checkpoint が 24→34→38→47 と単調に進み、保存コミットの連鎖と
  最終 DB の整合性を確認し **PASS**。
