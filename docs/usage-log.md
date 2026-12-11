# Gemini 使用量台帳（AI Dev Colony）

Gemini API の使用量（usageMetadata）を記録する台帳。

| 日時 (JST) | 用途 | モデル | 入力トークン | 出力トークン | 合計トークン | 備考 |
|---|---|---|---|---|---|---|
| 2026-12-08 14:50 JST | PR #7（Issue #1）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 7564 | 580 | 9986 | 思考トークン 1842。評価結果：100/100・mergeable・指摘なし |
| 2026-12-08 15:05 JST | PR #8（Issue #2）Gemini 評価 | gemini-3.6-flash | 6061 | 934 | 9801 | 思考トークン 2806。評価結果：100/100・mergeable・指摘なし（2回実行。1回目の使用量は取得し損ねたため2回目の値を記録） |
| 2026-12-08 15:2x JST | PR #9（Issue #3）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 6028 | 1123 | 10981 | 思考トークン 3830。評価結果：100/100・mergeable・指摘なし。gemini-3.6-flash は 60 秒タイムアウトが2回、gemini-3.5-flash-lite は 503 のため gemini-3.5-flash で評価 |
| 2026-12-08 15:3x JST | PR #10（Issue #4）Gemini 評価 | gemini-3.6-flash | 9394 | 519 | 12124 | 思考トークン 2211。評価結果：100/100・mergeable・指摘なし |
| 2026-12-08 20:4x JST | PR #11（Issue #5）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.6-flash は 503、gemini-3.5-flash は 60 秒タイムアウトのためフォールバック） | 6589 | 641 | 7230 | 評価結果：96/100・mergeable with minor notes。指摘は README 文末脱落 [中] とテスト環境の将来的懸念 [低]。README 指摘が実コードで裏付けられたため PR #11 はマージ保留 |
| 2026-12-08 21:0x JST | PR #11（Issue #5）Gemini 再評価（README 修正後） | gemini-3.1-flash-lite（gemini-3.6-flash は 60 秒タイムアウト、gemini-3.5-flash-lite と gemini-3.5-flash は 503 のためフォールバック） | 6191 | 523 | 6714 | 評価結果：100/100・mergeable・指摘なし。前回 [中] の README 文末脱落は修正済みと確認。PR #11 をマージ（6c73ff7） |
| 2026-12-08 21:2x JST | PR #12（Issue #6）Gemini 評価 | gemini-3.6-flash | 12349 | 914 | 15254 | 思考トークン 1991。評価結果：100/100・mergeable・指摘なし。PR #12 をマージ（2785f83） |
| 2026-12-09 01:1x JST | PR #19（Issue #13）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 503 のためフォールバック） | 4960 | 478 | 5438 | 評価結果：100/100・mergeable・指摘なし。PR #19 をマージ（be072f3） |
| 2026-12-09 01:2x JST | PR #20（Issue #14）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 60 秒タイムアウトのためフォールバック） | 5719 | 558 | 6277 | 評価結果：98/100・mergeable。[中] 指摘1件（test_results 偽装防止の堅牢化提案）は実コードで検証し、extra="forbid" による拒否とテストで担保済みのため非ブロッカーと判断。PR #20 をマージ（b68e81a9） |
| 2026-12-09 01:3x JST | PR #21（Issue #15）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 6792 | 902 | 10198 | 思考トークン 2504。評価結果：100/100・mergeable・指摘なし。PR #21 をマージ（9058beab） |
| 2026-12-09 01:5x JST | PR #22（Issue #16）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 503 のためフォールバック） | 948 | 1145 | 2093 | 評価結果：98/100・mergeable。[低] 指摘1件（live.py のマジックナンバー）のみで動作影響なし。PR #22 をマージ（693f673） |
| 2026-12-09 02:0x JST | PR #23（Issue #17）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 1190 | 1076 | 3844 | 思考トークン 1578。評価結果：100/100・mergeable・指摘なし。PR #23 をマージ（6043844） |
| 2026-12-09 02:2x JST | PR #24（Issue #18）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 7474 | 417 | 10363 | 思考トークン 2472。評価結果：96/100・mergeable・指摘なし。PR #24 をマージ（2170033） |
| 2026-12-09 02:5x JST | PR #31（Issue #25）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 60 秒タイムアウトのためフォールバック） | 3127 | 448 | 3575 | 評価結果：98/100・mergeable・指摘なし。PR #31 をマージ（4e312138） |
| 2026-12-09 03:1x JST | PR #32（Issue #26）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 60 秒タイムアウトのためフォールバック） | 7158 | 403 | 7561 | 評価結果：98/100・mergeable・指摘なし。PR #32 をマージ（767dab4b） |
| 2026-12-09 03:2x JST | PR #33（Issue #27）Gemini 評価 | gemini-3.5-flash-lite | 7486 | 645 | 8131 | 評価結果：98/100・mergeable with minor notes・指摘なし。PR #33 をマージ（04a5b342） |
| 2026-12-09 03:3x JST | PR #34（Issue #28）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 503 のためフォールバック） | 4253 | 723 | 4976 | 評価結果：98/100・mergeable。[低] 指摘1件（`is True` の冗長性）のみで動作影響なし。PR #34 をマージ（7b285cc6） |
| 2026-12-09 03:4x JST | PR #35（Issue #29）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 503 のためフォールバック） | 1059 | 364 | 1423 | 評価結果：100/100・mergeable・指摘なし。PR #35 をマージ（ab7f2487） |
| 2026-12-09 09:0x JST | PR #36（Issue #30）Gemini 評価 | gemini-3.5-flash-lite | 5837 | 315 | 6152 | 評価結果：98/100・mergeable・指摘なし。PR #36 をマージ（14db996e） |
| 2026-12-09 09:4x JST | PR #43（Issue #37）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 429 のためフォールバック） | 17361 | 646 | 18007 | 評価結果：マージ可・指摘なし。PR #43 をマージ（b81c3272） |
| 2026-12-09 09:5x JST | PR #44（Issue #38）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 7943 | 8 | 10840 | 思考トークン 2889。評価結果：マージ可・指摘なし。PR #44 をマージ（0d295939） |
| 2026-12-09 10:0x JST | PR #45（Issue #39）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 429 のためフォールバック） | 17582 | 459 | 18041 | 評価結果：マージ可・指摘なし。PR #45 をマージ（c76d4cba） |
| 2026-12-09 10:2x JST | PR #46（Issue #40）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 429 のためフォールバック） | 14621 | 515 | 15136 | 評価結果：マージ可・指摘なし。PR #46 をマージ（ba3334c8） |
| 2026-12-09 10:3x JST | PR #47（Issue #41）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 429 のためフォールバック） | 12803 | 561 | 13364 | 評価結果：98/100・mergeable・指摘なし。PR #47 をマージ（61414a2c） |
| 2026-12-09 10:5x JST | PR #48（Issue #42）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 10093 | 830 | 13908 | 思考トークン 2985。応答は取得したが本文の復号に失敗し判定には未使用。フォールバックで再評価 |
| 2026-12-09 10:5x JST | PR #48（Issue #42）Gemini 評価（2回目） | gemini-3.5-flash-lite（gemini-3.5-flash は 429 のためフォールバック） | 10093 | 736 | 10829 | 評価結果：100/100・mergeable・指摘なし。PR #48 をマージ（7341865d） |
| 2026-12-09 16:3x JST | PR #55（Issue #49）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 6253 | 1369 | 9552 | 思考トークン 1930。応答は取得したが表示が途中で切れたため判定には未使用。再評価で全文を確認 |
| 2026-12-09 16:4x JST | PR #55（Issue #49）Gemini 評価（2回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 6253 | 1263 | 9751 | 思考トークン 2235。評価結果：マージ可・指摘なし。PR #55 をマージ（f902fd7e） |
| 2026-12-09 16:5x JST | PR #56（Issue #50）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 3672 | 552 | 6364 | 思考トークン 2140。応答は取得したが表示が途中で切れたため判定には未使用。再評価で全文を確認 |
| 2026-12-09 16:5x JST | PR #56（Issue #50）Gemini 評価（2回目） | gemini-3.5-flash-lite（gemini-3.5-flash は 429 のためフォールバック） | 3672 | 568 | 4240 | 評価結果：マージ可・指摘なし。PR #56 をマージ（6d354c4） |
| 2026-12-09 17:0x JST | PR #57（Issue #51）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 4628 | 1499 | 8078 | 思考トークン 1951。応答は取得したが表示が途中で切れたため判定には未使用。再評価で全文を確認 |
| 2026-12-09 17:0x JST | PR #57（Issue #51）Gemini 評価（2回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 4628 | 1091 | 8235 | 思考トークン 2516。評価結果：マージ可・[低] 指摘1件（worker 呼び出しの引数順序）のみで動作影響なし。PR #57 をマージ（02153a12） |
| 2026-12-09 17:2x JST | PR #58（Issue #52）Gemini 評価 | gemini-3.5-flash | 1186 | 525 | 3072 | 思考トークン 1361。評価結果：マージ可・指摘なし。PR #58 をマージ（3dee22dd） |
| 2026-12-09 17:4x JST | PR #59（Issue #53）Gemini 評価（1回目） | gemini-3.5-flash | 未記録 | 未記録 | 未記録 | 思考トークン未記録。評価結果：マージ可・[低] 指摘1件（`candidate_directory` の `sleep` ガード）のみ。実コードで確認したところ誤検出のためマージ可と判断。使用量は出力の切り捨てにより usageMetadata を取得できず未記録 |
| 2026-12-09 17:4x JST | PR #59（Issue #53）Gemini 評価（2回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 9973 | 998 | 13248 | 思考トークン 2277。評価結果：マージ可・指摘なし。PR #59 をマージ（6b82bd72） |
| 2026-12-09 17:5x JST | PR #60（Issue #54）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 1564 | 701 | 3936 | 思考トークン 1671。評価結果：マージ可・指摘なし。PR #60 をマージ（13567b7c） |
| 2026-12-09 18:2x JST | PR #67（Issue #61）Gemini 評価 | gemini-3.5-flash | 7887 | 558 | 10626 | 思考トークン 2181。評価結果：マージ可・指摘なし。PR #67 をマージ（ba524292） |
| 2026-12-09 18:4x JST | PR #68（Issue #62）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 5465 | 966 | 9082 | 思考トークン 2651。応答の表示が途中で切れ全文を確認できず判定には未使用。再評価で全文を確認 |
| 2026-12-09 18:4x JST | PR #68（Issue #62）Gemini 評価（2回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 5465 | 563 | 8818 | 思考トークン 2790。評価結果：マージ可・指摘なし。PR #68 をマージ（f31e70d6） |
| 2026-12-09 18:5x JST | PR #69（Issue #63）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 4795 | 667 | 6954 | 思考トークン 1492。評価結果：マージ可・指摘なし。PR #69 をマージ（f533af48）。1回目の呼び出しは 60 秒タイムアウトのため再評価 |
| 2026-12-09 19:1x JST | PR #70（Issue #64）Gemini 評価 | gemini-3.6-flash | 8828 | 974 | 13624 | 思考トークン 3822。評価結果：マージ可・指摘なし。PR #70 をマージ（e9b2fa68）。1回目の応答は保存時に切断、2回目は 60 秒タイムアウトのため 3 回目で全文を確認 |
| 2026-12-09 19:2x JST | PR #71（Issue #66）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 1015 | 894 | 3682 | 思考トークン 1773。応答は取得したが表示が途中で切れ全文を確認できず判定には未使用。その後の 3.6-flash 2回は 60 秒タイムアウトのため 3.5-flash で再評価 |
| 2026-12-09 19:2x JST | PR #71（Issue #66）Gemini 評価（2回目） | gemini-3.5-flash | 1015 | 743 | 2652 | 思考トークン 894。評価結果：マージ可・指摘なし。PR #71 をマージ（ddb94004） |
| 2026-12-09 20:5x JST | PR #77（Issue #72）Gemini 評価（1回目） | gemini-3.5-flash | 未記録 | 未記録 | 未記録 | 思考トークン未記録。評価結果：マージ可・[中] 指摘1件（recommendation 直後イベントのインデックス固定前提）のみ。実コードで確認したところ、推薦・決定・担当変更の 4 記録は `backend/roles.py` の `record_handoff` が 1 つの atomic write で固定順に書き込むため、現行の書き手では間に別イベントは挿入されない。見逃しが起きても抽出なし（偽陽性なし）で安全側に倒れるためマージ可と判断。使用量は出力の切り捨てにより usageMetadata を取得できず未記録 |
| 2026-12-09 20:5x JST | PR #77（Issue #72）Gemini 評価（2回目） | gemini-3.5-flash | 1403 | 1071 | 5687 | 思考トークン 3213。評価結果：マージ可・[低] 指摘1件（同上、将来のイベント挿入への堅牢性のみ）のみで動作影響なし。PR #77 をマージ（a0814d4）。監視側で pytest を再実行し 462 件成功を確認 |
| 2026-12-09 21:0x JST | PR #78（Issue #73）Gemini 評価 | gemini-3.5-flash | 4690 | 543 | 7217 | 思考トークン 1984。評価結果：MERGEABLE・指摘なし。PR #78 をマージ（b1b4281）。監視側で pytest を再実行し 473 件成功を確認 |
| 2026-12-09 21:2x JST | PR #79（Issue #74）Gemini 評価 | gemini-3.5-flash-lite | 9930 | 493 | 10423 | 思考トークン未記録。評価結果：98/100・mergeable・指摘なし。gemini-3.5-flash は 503 のため 3.5-flash-lite で評価。PR #79 をマージ（a888a5c）。監視側で pytest を再実行し 479 件成功を確認 |
| 2026-12-09 21:3x JST | PR #80（Issue #76）Gemini 評価 | gemini-3.5-flash-lite | 3265 | 666 | 3931 | 思考トークン未記録。評価結果：100/100・MERGEABLE・指摘なし。gemini-3.5-flash は 429 のため 3.5-flash-lite で評価。PR #80 をマージ（2f6ed9a）。監視側で pytest を再実行し 479 件成功を確認 |
| 2026-12-10 21:0x JST | PR #82（Issue #81）Gemini 評価 | gemini-3.5-flash-lite | 10150 | 380 | 10530 | 評価結果：95/100・mergeable・指摘なし。gemini-3.5-flash は 503 のため 3.5-flash-lite で評価。PR #82 をマージ（e527a91）。監視側で pytest を再実行し 479 passed・1 skipped を確認、AC-10 は PASS に更新 |
| 2026-12-10 21:5x JST | PR #89（Issue #83）Gemini 評価（1回目） | gemini-3.6-flash（指定は gemini-3.5-flash） | 12108 | 1080 | 18539 | 思考トークン 5351。評価結果：条件付き可。[中] ps 依存と CI フレーク、[中] 子 stdout の json.loads 脆弱性、[低] pass_fds のロック継承（意図的設計のため誤検出）。CI pytest が失敗したためマージ保留し修正を依頼 |
| 2026-12-10 22:0x JST | PR #89（Issue #83）Gemini 再評価（修正後） | gemini-3.6-flash（指定は gemini-3.5-flash） | 1581 | 380 | 3302 | 思考トークン 1341。評価結果：100/100・mergeable・指摘なし。CI pytest 2件 success、監視側で COLUMNS=80 の pytest 再実行 482 passed・1 skipped を確認。PR #89 をマージ（f92060a） |
| 2026-12-10 22:2x JST | PR #90（Issue #84）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 6160 | 463 | 8788 | 思考トークン 2165。評価結果：100/100・mergeable・指摘なし。CI pytest 2件 success、監視側で pytest 再実行 488 passed・1 skipped を確認。PR #90 をマージ（3d1c940） |
| 2026-12-10 22:4x JST | PR #91（Issue #85）Gemini 評価 | gemini-3.5-flash-lite | 2894 | 380 | 3274 | 評価結果：98/100・mergeable・指摘なし。gemini-3.5-flash は 60 秒タイムアウトのため 3.5-flash-lite で評価。CI pytest 2件 success、監視側で pytest 再実行 489 passed・1 skipped を確認。PR #91 をマージ（71f27d2） |
| 2026-12-10 22:5x JST | PR #92（Issue #86）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 1021 | 858 | 4258 | 思考トークン 2379。評価結果：94/100・mergeable。[中] restore の os.link EXDEV は一時ディレクトリが配置先と同一親のため誤検出、[低]2件も安全側・タイムアウト実装済みで動作影響なし。CI pytest 2件 success、監視側再実行 490 passed・1 skipped・1 failed（VM の git ラッパーの hooksPath 注入による環境要因、CI では成功）。PR #92 をマージ（400aefb） |
| 2026-12-10 23:0x JST | PR #93（Issue #87）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 904 | 636 | 3440 | 思考トークン 1900。評価結果：98/100・mergeable。[低] StartLimit 記述形式の可読性のみで動作影響なし。CI pytest 2件 success。PR #93 をマージ（7f4b2f8）し、監視側 VM で監督方式を別 DB 検証（system manager 成立） |
| 2026-12-10 23:2x JST | PR #94（Issue #88）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 785 | 546 | 2595 | 思考トークン 1264。評価結果：100/100・mergeable・指摘なし。CI pytest 2件 success。PR #94 をマージ（4826339）し P8 完了、AC-07 PASS・受入基準 12/12 PASS。本番切替は本人確認待ちで NOT_RUN |
| 2026-12-11 02:18 JST | PR #98（Issue #95）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 503） | 988 | 724 | 1712 | 評価結果：98/100・mergeable・[低]1件（ラベル増加への注意のみ、動作影響なし）。CI pytest 2件 success。PR #98 をマージ（20e014a） |
| 2026-12-11 02:33 JST | PR #99（Issue #96）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash は 503） | 956 | 632 | 1588 | 評価結果：mergeable・[低]2件（マジックナンバー定数化、CSSクリーンアップ確認。動作影響なし）。AIっぽさ・真正性とも問題なし。CI pytest 2件 success。PR #99 をマージ（25e094c） |
| 2026-12-11 02:48 JST | PR #100（Issue #97）Gemini 評価 | gemini-3.5-flash-lite（gemini-3.5-flash はタイムアウト） | 1202 | 836 | 2038 | 評価結果：85/100・mergeable with notes。[中]1件は実状態DB照合をマージ後監視側に回す受入条件の解釈（依頼文どおりの分担で、PR本文・証拠・STATUSに明記）、[低]2件（ラベル省略の識別性、接続線の視認性。動作影響なし）。AIっぽさ・真正性とも問題なし。CI pytest 2件 success。PR #100 をマージ（f9b0f75） |
| 2026-12-11 10:1x JST | PR #105（Issue #101 P10-01）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 13300 | 980 | 19109 | 思考トークン 4829。評価結果：条件付き可。[中]役割値 propose が characterTone 未定義で灰色フォールバック（実コード裏付けあり。ただし服色は P10-02 の受入範囲で動作影響なしのため低重大度として明記し、#102 で必須修正としてマージ）、[低]ラウンジ開口部は南1箇所で設計どおり。CI pytest 2件 success。PR #105 をマージ（e2c7d33） |
| 2026-12-11 10:2x JST | PR #106（Issue #102 P10-02）Gemini 評価 | gemini-3.6-flash | 7382 | 779 | 11661 | 思考トークン 3500。評価結果：可・指摘なし。propose=青の服色修正、8方向（後方3方向目なし）、実状態連動の表情、タップ44px維持を確認。CI pytest 2件 success。PR #106 をマージ（0fff728） |
| 2026-12-11 10:3x JST | PR #107（Issue #103 P10-03）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 12969 | 1003 | 17346 | 思考トークン 3374。評価結果：マージ可。[中]loopOffset の未捕捉例外リスクは、現行経路（開口部 corridor 点と回廊区間上の補間点のみ）では到達不能と実コードで確認し低重大度として明記、#104 でフォールバック堅牢化を拾う。[低]matchMedia SSR 安全策は SSR なしのため対象外。CI pytest 2件 success。PR #107 をマージ（fb8b901） |
| 2026-12-11 10:48 JST | PR #108（Issue #104 P10-04）Gemini 評価 | gemini-3.6-flash | 13080 | 677 | 15502 | 思考トークン 1745。評価結果：マージ可・指摘なし。作業アニメーションは同一カーソルのイベント根拠（tool.started最新／working＋作業フェーズ）でのみ表示し、stale/paused/blocked/failed・移動中は出さない真正性、AI一覧の色・居場所がマップと共有、375px・タップ44px、loopOffsetフォールバック堅牢化を確認。CI pytest 2件 success。PR #108 をマージ（5b7a3b6） |
| 2026-12-11 17:18 JST | PR #112（Issue #109 P11-01）Gemini 評価 | gemini-3.6-flash（指定は gemini-3.5-flash） | 11746 | 443 | 19823 | 思考トークン 7634。評価結果：マージ可。[低]2件（accepted_path読み込みのOSError変換統一、atomic_writeのunlink冗長性。動作影響なし）。ファイルキュー・原子書き込み・idempotency再利用・strict検証・許可パス/diff上限・provider/session/usage記録・従来構成への切替、信頼側検証と独立セッションゲート維持を確認。CI pytest 2件 success。PR #112 をマージ（33bbb39）、Issue #109 クローズ |
