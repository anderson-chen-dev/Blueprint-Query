# Blueprint Query

**[インストール不要のデモを開く](https://blueprint-query-demo.pages.dev/?lang=ja)**　·　[繁體中文](../../README.md)　|　日本語　|　[English](../en/README.en.md)

プラント A（1100）とプラント B（1200）に共通する購買組織を、30 秒で調べてみましょう。

「プラント比較」を開き、図の中央の **P100** を選ぶと、名称が「本社購買」だと分かります。「プラントと購買組織の割当」から、両プラントへの割当を確認できます。デモには架空のデータを使用しており、SAP アカウントは不要です。

[![プラント A と B を比較し、P100 の名称と 1100、1200 への割当を確認する手順](../assets/plants-ja.gif)](https://blueprint-query-demo.pages.dev/?lang=ja)

## セキュリティと SAP への影響

| 確認項目 | デスクトップ版の動作 |
|---|---|
| SAP 側の準備 | 独自プログラムの導入は不要です。標準の ADT サービスと照会権限を管理者にご確認ください。 |
| 読み取り範囲 | 標準の SAP ADT で所定の設定と開発オブジェクトの一覧を読み取ります。初回は基本設定のみを取得します。以降の更新では、見込み件数と所要時間を確認してから実行できます。 |
| 保存先 | ローカルの `local/` に保存したスナップショットをオフラインで照会できます。SAP データを公開デモに送信することはありません。更新時には SAP への負荷と端末の空き容量をご確認ください。 |
| ABAP ソース | 利用者が確認したときだけ、SAP の権限に従ってその場で読み取ります。スナップショット、ログ、HTML ファイルには書き込みません。 |
| 接続とデータ保護 | Windows のユーザー単位で `ADT.ini` を保護します。初期設定では元の値を保存するため、フォルダーへのアクセスを制限してください。新規接続ではサーバー証明書の検証が初期設定で無効です。本番利用前に検証を有効にし、社内の証明書チェーンを確認してください。 |

## コンサルタントと IT 部門の活用例

- **組織と設定の確認**　会社コードからプラントと購買組織をたどれます。購買依頼タイプ ZR に対応する購買発注タイプが ZP かどうかも確認できます。
- **変更影響の調査**　購買パッケージから `ZMM_COMMON` の参照元を調べます。デモで見つかる 18 本のメインプログラムを基に、利用部門とテスト範囲を決めます。
- **技術移転**　コンサルタントの実演後、顧客の IT 担当者が同じ照会を行い、手順、取得日、結果、担当者を記録します。ECC 6.0 と S/4HANA の判定に応じて参照テーブルと項目を選びます。実際の取得範囲は各環境のサービス、項目、権限によって異なります。

## ソースから起動する

1. 64 ビット版 Windows に Tcl/Tk を含む Python 3.10 以降をインストールします。アプリは標準ライブラリで動作します。
2. ソース一式を展開し、**Blueprint Query.bat** をダブルクリックします。接続情報は端末の設定画面に入力します。`ADT.example.ini` の認証情報は空欄のままにしてください。
   - **SMICM** → **Goto → Services**（Shift+F1）を選び、Active Services で HTTPS 行の **Service Name/Port** を確認します。URL は `https://ホスト:ポート` の形式で入力します。`44300` は一例です。プロキシ経由の場合は SAP Basis に接続先 URL を確認してください。
   - **SICF** → 仮想ホストに `DEFAULT_HOST` を入力して F8 を押し、`default_host → sap → bc → adt`（ABAP Development Tools）を展開します。`/sap/bc/adt` と上位ノードが有効か確認します。無効な場合や参照権限がない場合は SAP Basis にご相談ください。初回設定画面は手順を案内するだけで、ポートの探索やサービスの有効化は行いません。
3. ログオン言語、サーバー証明書の検証、スナップショットのマスキングを設定し、保存します。初回取得後はオフラインで照会できます。画面の表示言語と SAP のログオン言語は個別に選べます。繁体字中国語、英語、日本語、簡体字中国語に対応しています。

<details>
<summary>SAP 接続ガイド · SMICM と SICF の操作図</summary>

初回設定時は画像をクリックすると拡大できます。小さな画面では「操作図を見る」を選択してください。起動後もサイドバーの「接続設定 → 操作図を見る」または Windows の編集画面の「操作図を見る」から 3 枚の操作図を確認できます。Esc キーで入力内容を保持したまま元の画面に戻ります。画像は端末内にあり、表示しても SAP へのログオンや設定の保存は行いません。実際のサービス状態は SAP GUI で確認してください。

**SMICM**　Services を選択し、HTTPS ポートを確認します。

![Goto メニューの Services](../assets/smicm-services.png)　![HTTPS 行のポート番号 44300 は一例](../assets/smicm-https.png)

**SICF**　サービスツリーで ABAP Development Tools を確認します。

![default_host の下にある sap、bc、adt ノード](../assets/sicf-adt.png)

</details>

[4 分間の操作動画（繁体字中国語字幕）](https://youtu.be/bYBY81MYlzM)　·　[日本語版 PDF のダウンロード申請](https://blueprint-query-demo.pages.dev/?lang=ja&action=pdf)　·　[技術移転](https://blueprint-query-demo.pages.dev/?lang=ja&action=transfer)

## 利用条件と作者

**Blueprint Query｜Created by Anderson**

企業の IT 部門と SAP コンサルタントは、[利用許諾条件](../../LICENSE) に従い、日常の照会とプロジェクトの技術移転に無償で利用できます。画面、出力一覧、文書の `Created by Anderson` 表示を残してください。署名の削除、他社ブランドへの変更、再包装しての転売は禁止されています。

[Anderson Chen · LinkedIn](https://www.linkedin.com/in/anderson-chen-28b84181/)　·　[メール](mailto:anderson.chen.work@gmail.com)
