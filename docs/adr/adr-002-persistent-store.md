# ADR-002：有限 tick の永続ストア

- 状態：Accepted（P5、2026-12-09）
- 根拠：[設計書 §9.2、§11、§12](../DESIGN.md)、[ADR-001 D3・D4](adr-001-initial-architecture.md)、[P5 設計の判断1](../design/p5-design-2026-12-09.md)

## 決定

方式Aでは、イベント列・タスク状態・チェックポイントを含む SQLite DB を、ADC リポジトリの専用ブランチ `adc-state` の `state.sqlite3` に保存する。既存の GitHub リポジトリと Git 権限で運用でき、追加契約や費用が発生しない。Git のコミット履歴で、各 tick が保存した DB とその sequence を追跡できる。

tick は開始時にリモートの先端から一時ディレクトリへ DB を取得する。正常終了後に SQLite の WAL をチェックポイントし、DB の差分がある場合にスナップショットをコミットする。コミットの親を取得時の先端に固定し、push にはその先端との一致を条件にする。初回はリモートブランチの不在を条件に、独立した履歴を作成する。

競合時は勝者のスナップショットを取得し直し、終了コード 1 と `StateConflict` を返す。ローカルの実行結果は破棄する。次回の tick は新しい先端から開始し、既存の期限切れリース回収と未処理タスク確認で再調停する。SQLite ファイルのバイナリマージは禁止する。本番の定期起動では、P5 設計に従い Actions の concurrency グループでも tick を直列化する。

## CLI

Git のコミット用ユーザー名・メールアドレスと、リモート読み書き用の認証を実行環境に設定する。認証には Git の credential helper などを使う。保存先リポジトリからは DB と過去のスナップショットが参照できるため、公開範囲に適したデータだけを保存する。

初回は対象プロジェクトとエージェントを登録済みの DB を `--db` で渡す。以降はリモートの DB で開始できる。

```sh
python -m backend tick --state-remote https://github.com/Ke-san0705/AIDevColony.git \
  --db initial.sqlite3 --project local-demo --agent demo-implementer
python -m backend tick --state-remote https://github.com/Ke-san0705/AIDevColony.git \
  --project local-demo --agent demo-implementer
```

`--state-remote` を省いた場合は、従来どおり `--db` で指定したローカル DB で tick を実行する。

## 却下した代替案

- Supabase の新規プロジェクト。無料枠の2件は既存プロジェクトで使用中であり、ADC のために枠を空けると他作品の稼働に影響する。
- 方式Bの常駐 worker と永続 DB まで保留。新規契約や常駐環境の準備が必要で、P5 で別起動を跨ぐ継続性を実証できない。
- Actions の cache・artifact。設計書 §9.2 では、キャッシュや成果物を重要状態の唯一の保存先とする構成を禁じている。

DB の履歴サイズや複数 worker の要件が方式Aの運用限界に達した時点で、方式Bと PostgreSQL への移行を再評価する。
