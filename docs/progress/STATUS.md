# ADC 進捗ステータス

- 実行ID：setup-2026-12-08
- 実行日時：2026-12-08（JST）
- Phase：P4（箱庭 UI）開始（2026-12-09）

## 現在の目標と進捗

- P0（調査・設計対応付け・ADR-001・バックログ v0.1・AC マッピング）完了
- GAD セットアップ完了：設計書・ADR・バックログ・受入表を本リポジトリへ登録し、P1 の Issue #1〜#6 を作成した
- P1-01 完了（2026-12-08）：PR #7 をマージ（a0bf984）、Issue #1 は自動クローズ。テスト 59 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし
- P1-02 完了（2026-12-08）：PR #8 をマージ（240233d）、Issue #2 は自動クローズ。テスト 67 件成功（監視側で再実行して確認。並行テストも 5 回繰り返し全回成功）、Gemini 評価 100/100・mergeable・指摘なし
- P1-03 完了（2026-12-08）：PR #9 をマージ（a92b9ea）、Issue #3 は自動クローズ。テスト 284 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし
- P1-04 完了（2026-12-08）：PR #10 をマージ（bf1ebb1）、Issue #4 は自動クローズ。テスト 314 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし
- P1-05 完了（2026-12-08）：PR #11 をマージ（6c73ff7）、Issue #5 は自動クローズ。テスト 318 件成功（監視側で再実行して確認）、Gemini 再評価 100/100・mergeable・指摘なし（初回評価の [中] 指摘＝README 文末脱落は本人の指示で Codex が 20:49 JST に修正コミット 947619f で復旧し、再評価で修正完了を確認）
- P1-06 完了（2026-12-08）：PR #12 をマージ（2785f83）、Issue #6 は自動クローズ。テスト 328 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし
- **P1 完了（2026-12-08）**：Issue #1〜#6 すべてクローズ。P1 出口テスト＝mock のみで実行核の1周（課題投入→tick 実行→検証・レビュー→統合判定→チェックポイント）が統合テストとして通ることを確認済み（PR #12 の tests/test_mock_demo.py、監視側で pytest 328 件成功を再実行して確認）。AC-01〜12 はすべて NOT_RUN のまま（VALIDATION.md のとおり。mock のみの結果で PASS にしない）

## P1 タスク

| タスク | Issue | 状態 |
|---|---|---|
| P1-01 リポジトリ骨格とイベント契約 | #1 | 完了（PR #7 マージ、2026-12-08） |
| P1-02 DB とイベントストア | #2 | 完了（PR #8 マージ、2026-12-08） |
| P1-03 タスク状態機械と Coordinator の核 | #3 | 完了（PR #9 マージ、2026-12-08） |
| P1-04 ポリシー・予算・停止コントローラ | #4 | 完了（PR #10 マージ、2026-12-08） |
| P1-05 tick 実行エンジン | #5 | 完了（PR #11 マージ、2026-12-08） |
| P1-06 mock adapter とデモ用シード | #6 | 完了（PR #12 マージ、2026-12-08） |

## P2 タスク

- P2 開始（2026-12-09）：P2 設計案（docs/design/p2-provider-design-2026-12-08.md）を本人が承認。BACKLOG に P2-01〜06 を追加し、Issue #13〜#18 を作成した
- P2-02 完了（2026-12-09）：PR #20 をマージ（b68e81a9）、Issue #14 は自動クローズ。テスト 347 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable。[中] 指摘1件（test_results 偽装防止の堅牢化提案）は実コードで検証し、extra="forbid" による拒否とテストで担保済みのため非ブロッカーと判断
- P2-03 完了（2026-12-09）：PR #21 をマージ（9058beab）、Issue #15 は自動クローズ。テスト 348 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし。AC-01 は実 Gemini API 未実行のため NOT_RUN のまま
- P2-04 完了（2026-12-09）：PR #22 をマージ（693f673）、Issue #16 は自動クローズ。テスト 353 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable。[低] 指摘1件（live.py の handoff 予算乗数 5 のマジックナンバー）のみで動作影響なしのためマージ。AC-03 は実 AI での実証までは NOT_RUN のまま
- P2-05 完了（2026-12-09）：PR #23 をマージ（6043844）、Issue #17 は自動クローズ。テスト 356 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし。AC-02/AC-04 は実 Gemini API での実証が未実施のため NOT_RUN のまま（PR 本文でも明記。P2-06 で証拠パックを作成する）
- P2-06 完了（2026-12-09）：PR #24 をマージ（2170033）、Issue #18 は自動クローズ。テスト 357 件成功（監視側で再実行して確認）、Gemini 評価 96/100・mergeable・指摘なし。AC-01〜04 は実 Gemini API での実証が未実施のため NOT_RUN のまま。VALIDATION.md に「P2-06 の判定根拠」（AC ごとの照合証拠と証拠パック採取手順）を記録済み
- **P2 完了（2026-12-09）**：Issue #13〜#18 すべてクローズ。P2 の完了は製品の完成ではない（AC-01〜12 はすべて NOT_RUN。VALIDATION.md のとおり、mock のみの結果で PASS にしない）。live モードの実測は未実施：監視側の実行環境では Gemini API への到達にプロキシ経由が必須だが、backend の aiohttp セッションがプロキシ環境変数を参照しないため直接接続できず実測に至らなかった（ClientConnectorSSLError: WRONG_VERSION_NUMBER）。証拠パックの採取手順は VALIDATION.md に記録済みで、直接到達できるローカル環境での実行が残課題

| タスク | Issue | 状態 |
|---|---|---|
| P2-01 Gemini adapter の実装 | #13 | 完了（PR #19 マージ、2026-12-09） |
| P2-02 Candidate のパッチ型への一般化 | #14 | 完了（PR #20 マージ、2026-12-09） |
| P2-03 3つの実個体の分離（live セッション） | #15 | 完了（PR #21 マージ、2026-12-09） |
| P2-04 議論と動的役割 | #16 | 完了（PR #22 マージ、2026-12-09） |
| P2-05 課題発見 | #17 | 完了（PR #23 マージ、2026-12-09） |
| P2-06 P2 出口の証明 | #18 | 完了（PR #24 マージ、2026-12-09） |

## P3 タスク

- P3 開始（2026-12-09）：P3 設計案（docs/design/p3-design-2026-12-09.md）をユーザーの新ルール「設計案ができたら本人の判断を待たず、即開発を開始する」により承認扱いで開始。BACKLOG に P3-01〜06 を追加し、Issue を作成した。P2 で残った live 実測の未実施（プロキシ制約）は P3-01 で対応する
- P3-01 完了（2026-12-09）：PR #31 をマージ（4e312138）、Issue #25 は自動クローズ。テスト 359 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable・指摘なし。監視側 VM のプロキシ経由で live-discover の初回 propose が成功したことを確認（tool.completed、model gemini-3.5-flash）
- P3-01 live 実測（2026-12-09）：監視側 VM から live-discover を実行し終了コード 0 で完了。2 件の課題（adult-boundary、double-coverage）を発見・処理し、fixture Git の main（e4c4cf14）に統合。AC-01・AC-02・AC-04 を PASS に更新（VALIDATION.md）。AC-03 は推薦・引き渡しのイベントが無かったため NOT_RUN のまま
- P3-02 開始（2026-12-09）：Codex タスクを開始（https://chatgpt.com/local/6b1844c0-1228-83ec-8dca-450d0650b151）。Recents に既存タスクなし、環境「AIDevColony」確認済み
- P3-02 完了（2026-12-09）：PR #32 をマージ（767dab4b）、Issue #26 は自動クローズ。テスト 366 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable・指摘なし
- P3-03 開始（2026-12-09）：Codex タスクを開始（https://chatgpt.com/local/6b1847cd-47c4-83e8-a0ac-5c51cf289147）。Recents に既存タスクなし、環境「AIDevColony」確認済み
- P3-03 完了（2026-12-09）：PR #33 をマージ（04a5b342）、Issue #27 は自動クローズ。テスト 370 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable with minor notes・指摘なし
- P3-04 開始（2026-12-09）：Codex タスクを開始（https://chatgpt.com/local/client-new-thread:c03376f8-ceab-4cb7-acba-0321c33f68fd）。Recents に既存タスクなし、環境「AIDevColony」確認済み
- P3-04 完了（2026-12-09）：PR #34 をマージ（7b285cc6）、Issue #28 は自動クローズ。テスト 372 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable・[低] 指摘1件（`is True` の冗長性）のみで動作影響なし
- P3-05 開始（2026-12-09）：Codex タスクを開始（https://chatgpt.com/local/6b184e91-5bbc-83e8-aca2-e35d75ad817c）。Recents に既存タスクなし、環境「AIDevColony」確認済み
- P3-05 完了（2026-12-09）：PR #35 をマージ（ab7f2487）、Issue #29 は自動クローズ。テスト 372 件成功（監視側で再実行して確認）、Gemini 評価 100/100・mergeable・指摘なし。CI ワークフロー本体の設置は本人のブラウザ経由が別途必要（P3 出口の任意項目）
- P3-06 開始（2026-12-09）：Codex タスクを開始（https://chatgpt.com/local/6b185215-38dc-83e8-8530-c723ed703158）。Recents に既存タスクなし、環境「AIDevColony」確認済み
- P3-06 完了（2026-12-09）：PR #36 をマージ（14db996e）、Issue #30 は自動クローズ。テスト 372 件成功（監視側で再実行して確認）、Gemini 評価 98/100・mergeable・指摘なし。監視側 VM で #29 マージ後のコードから live 実測を実行し（相関 ID c5d6d50a-de09-48eb-a0fb-e9eab85c69e5、終了コード 0）、2 件の課題（adult-boundary、double-coverage）を live モードで発見・処理し fixture Git の main（eb44e4b3）に統合。AC-02・AC-04 は P3-06 の判定根拠を VALIDATION.md に追加記録。AC-03・AC-05・AC-10 は NOT_RUN のまま。CI ワークフロー本体の設置は本人のブラウザ経由が別途必要（P3 出口の任意項目）
- **P3 完了（2026-12-09）**：Issue #25〜#30 すべてクローズ。P3 の完了は製品の完成ではない（AC の状態は VALIDATION.md のとおり。AC-01・AC-02・AC-04 は live 証拠付きで PASS、AC-03・AC-05〜AC-12 は NOT_RUN。mock のみの結果で PASS にしない）。P3 出口の証明：デモ repo で2つ以上の有益な課題を live モードで自主的に処理し、Git 証拠とともに VALIDATION.md を更新した（相関 ID c5d6d50a-de09-48eb-a0fb-e9eab85c69e5、fixture Git main eb44e4b3）。CI ワークフロー本体の .github/workflows/ への設置は未了で、本人のブラウザ経由が別途必要（P3 出口の任意項目）

| タスク | Issue | 状態 |
|---|---|---|
| P3-01 プロキシ対応と live 実測の再開 | #25 | 完了（PR #31 マージ、2026-12-09） |
| P3-02 worktree 隔離の実装 | #26 | 完了（PR #32 マージ、2026-12-09） |
| P3-03 信頼側のテスト実行と独立ゲート | #27 | 完了（PR #33 マージ、2026-12-09） |
| P3-04 成果統合 | #28 | 完了（PR #34 マージ、2026-12-09） |
| P3-05 CI ワークフローの用意 | #29 | 完了（PR #35 マージ、2026-12-09） |
| P3-06 P3 出口の証明 | #30 | 完了（PR #36 マージ、2026-12-09） |

## P4 タスク

- P4-01 完了（2026-12-09）：PR #43 をマージ（b81c3272）、Issue #37 は自動クローズ。テスト 379 件成功（監視側で再実行して確認）、Gemini 評価（gemini-3.5-flash-lite、3.5-flash は 429 のためフォールバック、18,007 トークン）マージ可・指摘なし

- P4-03 完了（2026-12-09）：PR #45 をマージ（c76d4cba）、Issue #39 は自動クローズ。テスト 400 件成功（監視側で再実行して確認）、frontend ビルド成功（tsc + vite、監視側で再実行して確認）、スクリーンショット3枚を目視確認（6部屋＋ラウンジのマップ、DEMO 表示、接続断時の「状態未確認」表示と最終同期時刻の保持、再接続後のカーソル41への反映）。Gemini 評価（gemini-3.5-flash-lite、3.5-flash は 429 のためフォールバック、18,041 トークン）マージ可・指摘なし

- P4-02 完了（2026-12-09）：PR #44 をマージ（0d295939）、Issue #38 は自動クローズ。テスト 399 件成功（監視側で再実行して確認）、Gemini 評価（gemini-3.5-flash、実際は gemini-3.6-flash で応答、10,840 トークン）マージ可・指摘なし

- P4-04 完了（2026-12-09）：PR #46 をマージ（ba3334c8）、Issue #40 は自動クローズ。テスト 401 件成功（PR 本文の申告。監視側での pytest 再実行は本回は実施できず）、frontend Playwright 2 件成功・ビルド成功（PR 本文の申告）、Gemini 評価（gemini-3.5-flash-lite、3.5-flash は 429 のためフォールバック、15,136 トークン）マージ可・指摘なし

- P4-05 完了（2026-12-09）：PR #47 をマージ（61414a2c）、Issue #41 は自動クローズ。テスト 407 件成功（監視側で再実行して確認）、frontend ビルド成功（監視側で再実行して確認。Playwright 3 件成功は PR 本文の申告）、Gemini 評価（gemini-3.5-flash-lite、3.5-flash は 429 のためフォールバック、13,364 トークン）98/100・マージ可・指摘なし。`stop` の監査イベントは `system.paused`（`payload.to` は STOPPED）で、API_CONTRACT.md に明記済み

- P4-06 完了（2026-12-09）：PR #48 をマージ（7341865d）、Issue #42 は自動クローズ。テスト 407 件成功（監視側で再実行して確認。CI の pytest も 2 件成功）、frontend ビルド成功・既存 Playwright 3 件成功（監視側で再実行して確認）、AC-09 の DEMO テスト成功（監視側で再実行して確認）。live の AC-09 テストは監視側で P3-06 の live-discover SQLite（相関 ID c5d6d50a-de09-48eb-a0fb-e9eab85c69e5）を指定して実行し成功。live の証拠（スクリーンショット3枚・event-ids.json）を docs/progress/evidence/ac09-live/ へ追加し、VALIDATION.md の AC-09 を PASS に更新。Gemini 評価（gemini-3.5-flash-lite、3.5-flash は 429 のためフォールバック、10,829 トークン）100/100・マージ可・指摘なし

- P4 完了（2026-12-09）：P4-01〜06 をすべて完了。P4 の出口である AC-09 は DEMO と live の両方の E2E で実イベントと表示の一致、接続断・再接続・リプレイの整合を確認し PASS。ただし P4 の完了は製品の完成ではない（AC-01・AC-02・AC-04・AC-09 は live 実測で PASS、AC-03 を含む残りは NOT_RUN。VALIDATION.md のとおり）

- P4 開始（2026-12-09）：P4 設計案（docs/design/p4-design-2026-12-09.md）をユーザーの新ルール「設計案ができたら本人の判断を待たず、即開発を開始する」により承認扱いで開始。BACKLOG に P4-01〜06 を追加し、Issue #37〜#42 を作成した。描画は軽量 Canvas のまま（Phaser は P4 設計で不採用と決定）。CI ワークフロー本体は 2026-12-09 10:34 に本人のブラウザ経由で `.github/workflows/pytest.yml` へ設置済み（コミット 1a9558a、初回 Actions 実行も成功。P3 出口の任意項目はこれで完了）

| タスク | Issue | 状態 |
|---|---|---|
| P4-01 Backend API と OpenAPI 契約 | #37 | 完了（PR #43 マージ、2026-12-09） |
| P4-02 Projection 層 | #38 | 完了（PR #44 マージ、2026-12-09） |
| P4-03 Frontend の骨格と Canvas マップ | #39 | 完了（PR #45 マージ、2026-12-09） |
| P4-04 詳細パネル・時系列・リプレイ | #40 | 完了（PR #46 マージ、2026-12-09） |
| P4-05 制御コマンド | #41 | 完了（PR #47 マージ、2026-12-09） |
| P4-06 P4 出口の証明 | #42 | 完了（PR #48 マージ、2026-12-09） |

## P5 タスク

- P5 開始（2026-12-09）：P5 設計案（docs/design/p5-design-2026-12-09.md）をユーザーの新ルール「設計案ができたら本人の判断を待たず、即開発を開始する」により承認扱いで開始。BACKLOG に P5-01〜06 を追加し、Issue #49〜#54 を作成した。永続ストアは専用ブランチ `adc-state` 方式に決定
- P5-01 完了（2026-12-09）：PR #55 をマージ（f902fd7e）、Issue #49 は自動クローズ。テスト 410 件成功（監視側で再実行して確認。CI の pytest も 2 件成功）、Gemini 評価（gemini-3.5-flash、実際は gemini-3.6-flash で応答、9,751 トークン）マージ可・指摘なし。AC-12・AC-06 は P5-01 では前提のみで、AC 自体の状態は変更しない（NOT_RUN のまま）
- P5-02 完了（2026-12-09）：PR #56 をマージ（6d354c4）、Issue #50 は自動クローズ。テスト 410 件成功（監視側で再実行して確認。CI の pytest も 2 件成功）、ローカル再現手順を監視側で実行し processed 1→0・チェックポイント 23→24 を確認（PR 本文の主張と一致）。Gemini 評価（gemini-3.5-flash-lite、3.5-flash は 429 のためフォールバック、4,240 トークン）マージ可・指摘なし。AC-12 は P5-02 では前提のみで、AC 自体の状態は変更しない（NOT_RUN のまま）。ワークフローの `.github/workflows/` への設置は本人のブラウザ経由が別途必要
- P5-03 完了（2026-12-09）：PR #57 をマージ（02153a12）、Issue #51 は自動クローズ。テスト 410 件成功（監視側で再実行して確認。CI の pytest も 2 件成功）、再現スクリプト `python -m docs.ci.verify_tick_recovery` を監視側で再実行し成功（4プロセス、sequence 1→6→17→18、SIGKILL による中断と期限切れリース回収、fencing 1→2、成果物 SHA-256 一致を確認。PR の証拠 JSON と構造一致）。Gemini 評価（gemini-3.6-flash、指定は gemini-3.5-flash、8,235 トークン）マージ可・[低] 指摘1件（worker 呼び出しの引数順序）のみで動作影響なし。AC-06 を PASS に更新（ローカルの独立ワーカーによる実証）、AC-12 は実 Actions の別 job とブラウザ閉鎖の証拠が未取得のため全体 NOT_RUN のまま。tick ワークフローの `.github/workflows/` への設置は本人のブラウザ経由が別途必要
- P5-04 完了（2026-12-09）：PR #58 をマージ（3dee22dd）、Issue #52 は自動クローズ。テスト 410 件成功（監視側で再実行して確認。CI の pytest も 2 件成功）、再現スクリプト `python -m docs.ci.verify_stop_resume` を監視側で再実行し成功（11回の別起動、sequence 1〜26 欠番なし、停止中の2回の tick は処理0・READY 課題を保持、明示 resume 後に1回だけ取得・SUCCEEDED、所有プロセスの回収を確認。PR の証拠と構造一致）。Gemini 評価（gemini-3.5-flash、3,072 トークン）マージ可・指摘なし。AC-07・AC-11 はローカル実証の根拠を VALIDATION.md に記録したが、実 Actions の別 job と製品プロセス回収の証拠が未取得のため全体 NOT_RUN のまま。tick ワークフローの `.github/workflows/` への設置は本人のブラウザ経由が別途必要
- P5-05 完了（2026-12-09）：PR #59 をマージ（6b82bd72、ドラフトで作成されたため Ready 化してからマージ）、Issue #53 は自動クローズ。テスト 416 件成功（監視側で再実行して確認。CI の pytest も 2 件成功。`test_serve_sse_appends_and_reconnects` のみ監視側環境で失敗したが main でも同一の失敗のため PR と無関係の既存事象）。Gemini 評価（gemini-3.6-flash、指定は gemini-3.5-flash、2回目 13,248 トークン）マージ可・指摘なし。1回目の [低] 指摘1件（`candidate_directory` の `sleep` ガード）は実コードで確認したところ誤検出（`remaining()` は期限切れ時に ProviderTimeout を送出するため負値は sleep に渡らない）。AC-08 を PASS に更新（ローカルの live CLI による実証。費用は `unknown` で呼び出し回数制限）、AC-05 は実 Gemini API 成功後の再配信が未実施のため NOT_RUN のまま。tick ワークフローの `.github/workflows/` への設置は本人のブラウザ経由が別途必要
- P5-06 完了（2026-12-09）：PR #60 をマージ（13567b7c）、Issue #54 は自動クローズ。テスト 416 件成功（監視側で再実行して確認。CI の pytest も 2 件成功）、verify_tick_recovery／verify_stop_resume を監視側で再実行し成功（PR の証拠 JSON と構造一致：sequence 1〜18／1〜26 欠番なし、fencing 1→2、SHA-256 の run 内一致）。Gemini 評価（gemini-3.6-flash、指定は gemini-3.5-flash、3,936 トークン）マージ可・指摘なし。証拠パック（docs/progress/evidence/p5-06/）と運用手順書（docs/OPERATIONS.md）を追加。AC-06・AC-08 は PASS のまま、AC-05・07・11・12 は実 Actions の証拠が未取得のため NOT_RUN のまま。tick ワークフローの `.github/workflows/` への設置は本人のブラウザ経由が別途必要
- **P5 完了（2026-12-09）**：Issue #49〜#54 すべてクローズ。P5 の完了は製品の完成ではない（AC-01・AC-02・AC-04・AC-06・AC-08・AC-09 は live／ローカル実測で PASS、AC-03・AC-05・AC-07・AC-10・AC-11・AC-12 は NOT_RUN。VALIDATION.md のとおり、mock のみの結果で PASS にしない）。tick ワークフローの `.github/workflows/` への設置は本人のブラウザ経由が未了で、実 Actions の別 job による継続・停止・再開の証拠（AC-05・07・11・12 の全体 PASS に必要）は未採取

| タスク | Issue | 状態 |
|---|---|---|
| P5-01 永続ストア基盤（state ブランチ同期） | #49 | 完了（PR #55 マージ、2026-12-09） |
| P5-02 Actions tick ワークフローの用意 | #50 | 完了（PR #56 マージ、2026-12-09） |
| P5-03 別起動を跨ぐ継続・復旧の実証 | #51 | 完了（PR #57 マージ、2026-12-09） |
| P5-04 停止・再開・待機の実証 | #52 | 完了（PR #58 マージ、2026-12-09） |
| P5-05 冪等性・制限遵守の実証 | #53 | 完了（PR #59 マージ、2026-12-09） |
| P5-06 P5 出口の証明 | #54 | 完了（PR #60 マージ、2026-12-09） |


## P6 タスク

- P6 開始（2026-12-09）：P6 設計案（docs/design/p6-design-2026-12-09.md）をユーザーの新ルール「設計案ができたら本人の判断を待たず、即開発を開始する」により承認扱いで開始。BACKLOG に P6-01〜06 を追加し、Issue を作成した。残る未検証 AC（03・05・07・10・11・12）の実証と、比較実験（experiment_group_id）の実装。Codex／Muse の製品内 adapter 化は P6 では実装しない（設計案の判断2）
- P6-01 完了（2026-12-09）：PR #67 をマージ（ba524292）、Issue #61 は自動クローズ。テスト 417 件成功（CI check-runs 2件とも success）、Playwright 3 件成功（PR 本文申告）。Gemini 評価（gemini-3.5-flash、10,626 トークン）マージ可・指摘なし。Cloud で live-discover（ac03-handoff）を実行したが GEMINI_API_KEY 未設定で認証前チェックにより終了コード 1、推薦・引き渡しは観測されず、AC-03 は NOT_RUN のまま VALIDATION.md に判定根拠を記録（Issue の受入条件どおり）。自動テストの結果は live 判定に使用していない
- P6-02 完了（2026-12-09）：PR #68 をマージ（f31e70d6）、Issue #62 は自動クローズ。テスト 417 件成功（CI check-runs 2件とも success、監視側ローカル再実行でも 417 passed）。Gemini 評価（gemini-3.6-flash、8,818 トークン）マージ可・指摘なし。Cloud で採取スクリプトを実行したが GEMINI_API_KEY 未設定で終了コード 2、実 Gemini API の通信・再配信は未実施のため AC-05 は NOT_RUN のまま VALIDATION.md に判定根拠を記録（Issue の受入条件どおり）。テストデータは live 証拠に含めていない
- P6-03 完了（2026-12-09）：PR #69 をマージ（f533af48）、Issue #63 は自動クローズ。テスト 456 件成功（CI check-runs 2件とも success、監視側ローカル再実行でも 456 passed）。Gemini 評価（gemini-3.6-flash、指定は gemini-3.5-flash、6,954 トークン）マージ可・指摘なし。Cloud で rootless Docker による検証器のコンテナ実行を確認、監視側 VM は BLOCKED。AC-10 全体は NOT_RUN のまま VALIDATION.md に判定根拠を記録（Issue の受入条件どおり）
- P6-04 完了（2026-12-09）：PR #70 をマージ（e9b2fa68、squash）、Issue #64 は自動クローズ。テスト 462 件成功（CI check-runs 2件とも success、監視側ローカル再実行でも 462 passed）。Gemini 評価（gemini-3.6-flash、13,624 トークン）マージ可・指摘なし。設計書 §6.2 どおり同一 base SHA・共通テスト条件・個別ブランチ・独立ワークツリーで 2 仮説を並行試行し、experiment_group_id で関連付けた比較結果と採用／不採用理由をイベントに記録。イベント契約 v1 は不変（新規イベント種別なし、schema_version 1）。低重大度の所感 1 件（非採用だがゲート合格の候補の experiment.completed の status は "eligible" のままで、decision.made 側で ranked_lower_on_* として不採用理由を記録する。挙動に影響なし）は次回以降の参考として記録
- P6-05 完了（設置待ち、2026-12-09）：tick ワークフロー（docs/ci/tick.yml）の設置状態を API で確認したところ 404（未設置）。受入条件どおり「設置待ち」を VALIDATION.md に記録し、AC-07・AC-11・AC-12 は NOT_RUN のまま Issue #65 をコメント付きでクローズ（Codex タスクは開始せず、PR なし）。設置後に実 Actions の証拠を取る場合は Issue を開き直すこと
- P6-06 完了（2026-12-09）：PR #71 をマージ（ddb94004、squash）、Issue #66 は自動クローズ。証拠パック docs/progress/evidence/p6-06/ を作成し、VALIDATION.md に P6-06 の判定根拠（対象 AC 6 件の判定、Codex／Muse adapter の判断、範囲外項目）を記録。対象 AC はすべて NOT_RUN のまま。テストは CI check-runs 2件とも success（PR 本文は 462 件成功と報告）。監視側のローカル再実行は今回は未実施（クローン内容の実行リスクチェックにより git／pytest の実行が制限されたため。CI の成功を証拠とする）。Gemini 評価（gemini-3.5-flash、2,652 トークン）マージ可・指摘なし。参照リンク（p5-06 の証拠 JSON、fixtures/ac03-handoff/README.md、docs/ci/tick.md、README の比較実験節）はすべて存在を確認
- **P6 完了（2026-12-09）**：Issue #61〜#66 すべてクローズ。P6 の完了は製品の完成ではない（AC-03・AC-05・AC-07・AC-10・AC-11・AC-12 は NOT_RUN。VALIDATION.md のとおり、mock のみの結果で PASS にしない）。tick ワークフローは未設置のため実 Actions の証拠は未取得（P6-05 の設置待ち記録のとおり。設置後に Issue を開き直して証拠を取る）

| タスク | Issue | 状態 |
|---|---|---|
| P6-01 AC-03 の live 実証 | #61 | 完了（PR #67 マージ、2026-12-09） |
| P6-02 AC-05 の live 実証 | #62 | 完了（PR #68 マージ、2026-12-09） |
| P6-03 AC-10 の全体判定 | #63 | 完了（PR #69 マージ、2026-12-09） |
| P6-04 比較実験（experiment_group_id）の実装 | #64 | 完了（PR #70 マージ、2026-12-09） |
| P6-05 実 Actions 証拠の取得 | #65 | 完了（設置待ちとしてクローズ、2026-12-09） |
| P6-06 P6 出口の証明 | #66 | 完了（PR #71 マージ、2026-12-09） |

## pytest ワークフローの設置手順（P3-05）

提案ファイルは [`docs/ci/pytest.yml`](../ci/pytest.yml)。`.github/workflows/` 配下への書き込みには PAT の制約があるため、設置する場合は本人が GitHub のブラウザ画面で次の手順を実施する。

1. Issue #29 の PR がマージされたら、リポジトリの `main` で `docs/ci/pytest.yml` を開き、Raw 表示から内容をコピーする。
2. GitHub の **Code → Add file → Create new file** で、ファイル名に `.github/workflows/pytest.yml` を入力し、コピーした YAML を貼り付ける。
3. **Commit changes…** から新しいブランチにコミットし、`main` 宛ての PR を作成する。PR の **Checks** で `pytest` の成功を確認してマージし、マージ後は **Actions** タブで `main` への push による実行を確認する。

設置は P3 出口の任意項目。設置前は Python 3.12 の環境でリポジトリのルートから次を実行し、同じテスト結果を確認できる。Gemini API キーの設定は不要。

```sh
python -m pip install -r tests/requirements.txt
python -m pytest
```

## AC-01〜12 の状態

**AC-01〜12 は 12/12 PASS。**AC-06 は P5-03 のローカル独立ワーカー実証で PASS に更新（2026-12-09）。AC-08 は P5-05 のローカル live CLI 実証で PASS に更新（2026-12-09）。AC-03 は P7-01 の監視側 live 実行で PASS に更新（2026-12-09）、AC-05 は P7-02 の監視側 live 実行で PASS に更新（2026-12-09）。AC-11・AC-12 は P7-04 再開の実 Actions 証拠で PASS に更新（2026-12-10）。AC-07 は P8-03 の監視側 VM 実証で PASS に更新（2026-12-10）。[P8-06 の判定根拠](VALIDATION.md#p8-06-の判定根拠issue-88)。P1 の出口テストは AC の前提整備であり、AC の状態は変えない。

## 費用・利用量

- Gemini 使用量は docs/usage-log.md に記録する（PR #7・#8・#9 の評価分を記録済み）
- 追加費用・新規契約なし

## 障害・未確認事項

- Codex 環境「AIDevColony」は Publish 済みで新規タスクの Location として選択可能（2026-12-08 14:35 に #1 の開始で確認、14:54 に #2 の開始、15:07 に #3 の開始でも確認）
- BACKLOG／Issue #1 本文の「§7 の21種」は設計書の記載と不一致だった（設計書 §7 は20種）。BACKLOG 側の表記は 2026-12-09 に20種へ修正済み（Issue #1 本文はクローズ済みのため履歴として残る）
- Gemini API の一時的な不調（2026-12-08 15:2x、PR #9 評価時）：gemini-3.6-flash は 60 秒タイムアウトが2回連続、gemini-3.5-flash-lite は 503 Service Unavailable。gemini-3.5-flash で評価を実施し成功
- Gemini API の一時的な不調（2026-12-08 21:0x、PR #11 再評価時）：gemini-3.6-flash は 60 秒タイムアウト、gemini-3.5-flash-lite と gemini-3.5-flash は 503 Service Unavailable。gemini-3.1-flash-lite で評価を実施し成功
- live 実測の環境制限（2026-12-09 02:2x、P2-06）：監視側の実行環境では Gemini API への到達にプロキシ経由が必須だが、backend/gemini_adapter.py の aiohttp セッションがプロキシ環境変数を参照しないため、live-discover の初回 propose 呼び出しが ClientConnectorSSLError（WRONG_VERSION_NUMBER）で失敗。Gemini API キーのサロゲート認証自体は到達確認済み（プロキシ経由の到達テストで Google 側 503 を確認＝認証は通っている）。対応は直接到達できるローカル環境での実行、またはプロキシ参照対応のいずれかを本人の判断で決める。製品コードの不具合ではなく実行環境の制約のため、PR #24 のマージ判断には影響しない

## 次に自律実行するタスク・再開条件

- P4 完了（2026-12-09）。P4-01〜06 をすべて完了。P1〜P4 の完了は製品の完成ではない（AC-01・AC-02・AC-04・AC-09 は live 実測で PASS、AC-03 を含む残りは NOT_RUN。VALIDATION.md のとおり）
- P5 開始（2026-12-09）：P5 設計案（docs/design/p5-design-2026-12-09.md）をユーザーの新ルールにより承認扱いで開始。BACKLOG に P5-01〜06 を追加し、Issue を作成した。永続ストアは専用ブランチ `adc-state` 方式に決定。P5 の完了も製品の完成ではない
- P6 開始（2026-12-09）：P6 設計案（docs/design/p6-design-2026-12-09.md）をユーザーの新ルールにより承認扱いで開始。BACKLOG に P6-01〜06 を追加し、Issue を作成した。残る未検証 AC（03・05・07・10・11・12）の実証と、比較実験（experiment_group_id）の実装。Codex／Muse の製品内 adapter 化は P6 では実装しない。P6 の完了も製品の完成ではない
- P6 完了（2026-12-09）：Issue #61〜#66 すべてクローズ。P6 の完了は製品の完成ではない（AC-03・AC-05・AC-07・AC-10・AC-11・AC-12 は NOT_RUN。VALIDATION.md のとおり）。tick ワークフローは未設置のため実 Actions の証拠は未取得（設置後に Issue を開き直して証拠を取る）
- P7 完了（2026-12-09）：Issue #72〜#76 すべてクローズ。P7 の完了は製品の完成ではない（AC-03・AC-05 は live 実測で PASS、AC-07・AC-10・AC-11・AC-12 は NOT_RUN。VALIDATION.md のとおり）。tick ワークフローは未設置のため実 Actions の証拠は未取得（設置後に Issue を開き直して証拠を取る）




## P7 タスク

- P7 開始（2026-12-09）：P7 設計案（docs/design/p7-design-2026-12-09.md）をユーザーの新ルール「設計案ができたら本人の判断を待たず、即開発を開始する」により承認扱いで開始。ユーザーが 2026-12-09 に「次の Phase を設計する」を選択したことを受けて設計した。BACKLOG に P7-01〜05 を追加し、Issue #72〜#76 を作成した。テーマは「未検証 AC の決着」のみで新機能は入れない。実行方式の転換（設計案の判断1）：AC-03・AC-05 の live 実行は監視側で行い、Codex の担当は観測シナリオと検証スクリプトの実装まで。Codex／Muse の製品内 adapter 化は P7 でも実装しない（設計案の判断4）。tick ワークフローは未設置のまま（ユーザーは「後でまとめて設置する」と決定済み。P7-04 は設置待ちなら NOT_RUN のまま閉じる）

| タスク | Issue | 状態 |
|---|---|---|
| P7-01 AC-03 観測シナリオの実装 | #72 | 完了（PR #77 をマージ a0814d4、Issue #72 クローズ。監視側 live 実行で AC-03 のイベント列を同一相関 ID で確認し、VALIDATION.md で AC-03 を PASS に更新。証拠は監視側に保管） |
| P7-02 AC-05 再配信シナリオの実装 | #73 | 完了（PR #78 をマージ b1b4281、Issue #73 クローズ。監視側 live 実行で AC-05 の再配信前後の照合項目がすべて一致し、VALIDATION.md で AC-05 を PASS に更新。証拠は監視側に保管） |
| P7-03 AC-10 検証器のコンテナ隔離ランナー | #74 | 完了（PR #79 をマージ a888a5c、Issue #74 クローズ。監視側で pytest を再実行し 479 件成功。AC-10 全体は NOT_RUN のまま維持し、判定根拠を VALIDATION.md に記録） |
| P7-04 実 Actions 証拠の取得 | #75 | 完了（2026-12-10、Issue #75 を開き直して実 Actions 証拠を取得しクローズ。ADC tick の別 job 4 件（run 48475643305／48492957489／48493416299／48494142150、すべて success）で checkpoint 24→34→38→47 と adc-state 保存コミットの連鎖を確認。AC-11・AC-12 を PASS に更新、AC-07 は停止維持と明示再開を実証したが「製品による稼働中の所有プロセス回収」の証拠が残り NOT_RUN のまま。判定根拠は VALIDATION.md の P7-04 再開節、証拠パックは docs/progress/evidence/p7-04-actions/） |
| P7-05 P7 出口の証明 | #76 | 完了（PR #80 をマージ 2f6ed9a、Issue #76 自動クローズ。証拠パック docs/progress/evidence/p7-05/README.md を集約し、VALIDATION.md に P7-05 の判定根拠を記録。AC-03・AC-05 は PASS、AC-07・AC-10・AC-11・AC-12 は NOT_RUN のまま） |

- Issue #81 実装・検証完了（2026-12-10）。Codex Cloud の実 rootless Docker で未信頼入力から拒否、候補検証、統合判定までを通し、AC-10 を PASS に更新した。対象試験 1 件と既存 479 件が成功。[判定根拠](VALIDATION.md#issue-81-の判定根拠ac-10)・[証拠パック](evidence/ac10-issue-81/README.md)

## P8 タスク

- P8 開始（2026-12-10）：P8 設計案（docs/design/p8-design-2026-12-10.md）を本人の指示「その設計に移行してください」により開始。テーマは常駐 worker への移行と AC-07 の決着。残る未検証は AC-07 の「製品による稼働中の所有プロセス回収」の一点のみで、tick 方式では実証対象が無いため設計書 §9.2 の方式 B へ移行する。常駐先は監視側 VM（systemd サービス）、0 円ルール維持、demo モードで開始（live 常駐化は範囲外）。BACKLOG に P8 節を追加し、Issue #83〜#88 を作成した。検証が済むまで現行 tick＋代替起動ジョブは止めない

| タスク | Issue | 状態 |
|---|---|---|
| P8-01 常駐 worker 核 | #83 | 完了（2026-12-10、PR #89 をマージ f92060a、Issue #83 自動クローズ。親 worker＋独立プロセスグループの所有子プロセス、短いトランザクション分解、flock 二重起動拒否、ADR-003。初回 CI は ps 出力 80 桁切り詰めで失敗し、`ps -ww` と子 stdout 最終行パースの修正後に CI pytest 2件 success、監視側再実行 482 passed・1 skipped。AC-07 は NOT_RUN のまま） |
| P8-02 停止・回収機構 | #84 | 完了（2026-12-10、PR #90 をマージ 3d1c940、Issue #84 自動クローズ。組織状態の監視、stop／pause／親 SIGTERM での所有プロセスグループ回収（SIGTERM→猶予→SIGKILL→waitpid、孤児孫も subreaper で回収）、RETRY_WAIT 調停と明示 resume 後の再取得。CI pytest 2件 success、監視側再実行 488 passed・1 skipped。AC-07 の正式判定は P8-03 の監視側実実行待ちで NOT_RUN のまま） |
| P8-03 AC-07 実証試験 | #85 | 完了（2026-12-10、PR #91 をマージ 71f27d2、Issue #85 自動クローズ。CI pytest 2件 success、監視側再実行 489 passed・1 skipped。マージ後、監視側 VM で AC-07 実証を実行し全観測を確認、AC-07 を PASS に更新。証拠は docs/progress/evidence/p8-03/） |
| P8-04 状態 DB 移行と adc-state 同期 | #86 | 完了（2026-12-10、PR #92 をマージ 400aefb、Issue #86 自動クローズ。VM 永続領域の SQLite WAL を正本とし、チェックポイント後スナップショットを force-with-lease で adc-state へ公開、競合時は上書きせず system.degraded を記録して受付を閉じる。restore-state で検証付き復元。CI pytest 2件 success。監視側再実行は 490 passed・1 skipped・1 failed で、失敗は監視 VM の git ラッパーが core.hooksPath=/dev/null を注入しテスト用 pre-push フックが無効化される環境要因（CI では成功）。本番 adc-state 接続・切替は P8-05 で NOT_RUN） |
| P8-05 systemd 監督と移行手順 | #87 | 完了（2026-12-10、PR #93 をマージ 7f4b2f8、Issue #87 自動クローズ。監視側 VM で監督方式を別 DB 検証し system manager 方式が成立：起動・SIGKILL 後再起動・子実行中の stop 回収（0.376 秒、RETRY_WAIT・リース解放）・明示 stop 後再起動なしを実測し OPERATIONS.md に記録。user manager はバス接続不可で BLOCKED。切替自体（代替ジョブ停止・本番 DB 配置・worker 常駐開始・旧経路停止）は本人の確認待ちで NOT_RUN） |
| P8-06 P8 出口の証明 | #88 | 完了（2026-12-10、[証拠パック](evidence/p8-06/README.md)と[判定根拠](VALIDATION.md#p8-06-の判定根拠issue-88)を記録） |

- **P8 完了（2026-12-10）**：P8-01〜06 の実装・検証・出口記録が完了。AC-07 は監視側 VM の実証で PASS、受入基準は **12/12 PASS**。別 DB での監督検証では system manager 方式が成立し、user manager は `BLOCKED`。
- **本番切替を実施（2026-12-11 00:41〜00:43 JST、本人の承認後）**：代替起動ジョブを停止・削除し、最終 tick run 48583443977（success）完了後に adc-state tip def64019 から正本 DB を監視 VM の永続領域へ配置（integrity ok、checkpoint sequence 52、タスク3件 SUCCEEDED）。worker は system manager の adc-worker.service として常駐開始・enable 済みで、起動前後の状態一致を確認。ただし監視 VM に Git の push 認証情報が無いため worker は `--state-remote` 省略でローカル DB のみを正本としており、adc-state への公開は当初認証情報待ちで未有効化だったが、下記の API ミラー方式で有効化済み。tick schedule の無効化は本人のブラウザ作業のため未実施（任意）。VM 置換後の復旧は `NOT_RUN`。[監視側の実施記録](../OPERATIONS.md#監視側の実施記録雛形)
- **adc-state 公開を API ミラー方式で有効化（2026-12-11 01:20 JST、本人の承認後）**：専用トークンの安全な登録が不成立だったため、運用側スクリプトが DB の整合スナップショットを取り、tip sidecar と adc-state 先端の一致を確認してから Git Data API（force なし）で公開し、成功後に sidecar を更新する。不一致時は公開せず競合として報告する。製品本体の git 同期は未有効化のまま。初回公開 tip def64019→018673ca（checkpoint sequence 52、blob 照合一致）、2回目は変化なしスキップを確認。以後は1時間ごとの定期ジョブで実行し、失敗・競合時のみ報告する。[監視側の実施記録](../OPERATIONS.md#監視側の実施記録雛形)
- P8 の範囲外：live 常駐化、UI 常駐の本格化・外部公開、複数 worker・複数プロジェクト、PostgreSQL 移行、Codex／Muse の製品内 adapter 化。[P8 出口の証拠パック](evidence/p8-06/README.md#p8-の範囲外)

## P9 タスク（箱庭UI刷新）

- P9 開始（2026-12-11）：本人の方向指示（アイソメトリックなオフィス・ドールハウス、簡素なキャラクター、会社フロアのイメージ）を受け、設計書 docs/design/p9-design-2026-12-11.md を作成。本人の standing rule（設計案ができたら即開発開始）により開始。フロントエンドのみの刷新で、Backend API・イベント契約 v1 は変更しない。実状態と矛盾する演出は禁止（AC-09 真正性を維持）

- **P9 完了（2026-12-11）**：#95（PR #98）のアイソメトリック描画、#96（PR #99）の状態連動キャラクター、#97 のレスポンシブ調整・回帰検証を実施。375px／1440px の表示、操作領域44px以上、文字コントラスト比4.5:1以上を確認。スクリーンショットと DEMO DB の照合は [P9-03 の証拠記録](evidence/p9-03/README.md) を参照。実状態 DB での最終照合はマージ後に監視側が行う。

## P10〜P12

- **P10 箱庭UI再設計 完了（2026-12-11）**：回廊型レイアウト・中央ラウンジ・外周6室、部屋色統一、部屋名のみマップ表示しAI名・状態は別UI一覧、大きな丸い頭に小さな体・服色区別・8方向のキャラクター、部屋専用作業アニメーション（#101〜#104全てマージ・クローズ）。常駐worker側への新UI反映は未実施（配置先更新手順の決定が残件）。
- **P11 橋渡し方式最小実証 部分成功（2026-12-11）**：#109・#110完了。#111はCodex Cloud環境で実施し、adult-boundaryはpropose→implement→隔離検証→review→統合まで成立、double-coverageは統合後検証のtest_timeoutでロールバック。UI撮影・照合とstop・再開通し確認は未判定。次手は本人判断待ち。
- **P12 BYO最小実証 成功（2026-12-14）**：#116 CliAdapter（Claude Code CLI reviewer、PR #118）、#119 Codex CLI対応追加（PR #120）マージ済み。#117実証は本人のPCのWSL2＋Ubuntu上で、planner=claude-bridge／implementer=codex-bridge（マル中継）／reviewer=codex-cli（ChatGPT Plusログイン、Codex CLI v0.177.4）で実施し、2課題（adult-boundary、double-coverage）とも一続きに完了。reviewは実Codex CLI経由（provider=codex-cli、session_ref=thread_id、strict検証通過）、docker隔離検証合格、費用発生なし。判定条件6点すべて達成（UI表示確認は2026-12-15に本人のChromeで実施し、稼働状態SUCCEEDED・AI一覧のprovider表示・箱庭マップが実状態と一致することを確認）。#117はクローズ済み。Claude Code CLI経路は無料プランでログイン不可のため未実証（有料プラン利用者向けに残置）。
