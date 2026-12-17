# Blueprint Query

**[Try the demo in your browser](https://blueprint-query-demo.pages.dev/?lang=en)** · [繁體中文](../../README.md) | [日本語](../ja/README.ja.md) | English

Take 30 seconds to answer a purchasing question. Which purchasing organization do Plant A (1100) and Plant B (1200) share?

Open **Compare plants** and select **P100** in the center. The name is **Corporate purchasing**. Follow **Plant to purchasing organization** to check both assignments. The demo uses fictional data and requires no SAP account.

[![Compare Plant A and Plant B, select P100, then verify the assignments to plants 1100 and 1200](../assets/plants-en.gif)](https://blueprint-query-demo.pages.dev/?lang=en)

## Security and impact on SAP

| IT review | How the desktop application works |
|---|---|
| SAP installation | No custom programs to install in SAP. Ask your administrator to check the standard ADT services and display authorizations. |
| Read access | Standard SAP ADT reads a defined set of settings and repository metadata. The first run captures core settings. For later refreshes, review estimated rows and time before confirming. |
| Data location | Search local snapshots in `local/` offline. The application does not send SAP data to the public demo. Refreshing queries SAP again, so allow for server load and local disk space. |
| ABAP source | Confirm each live read. Access depends on your SAP permissions. The application keeps source out of snapshots, logs and HTML files. |
| Connection settings | Windows protects `ADT.ini` for the current user. Snapshots retain original values by default. Restrict access to the folder. New connections skip certificate verification by default. Enable verification and check the corporate trust chain before production use. |

## What consultants and IT teams can check

- **Organization and settings**. Follow a company code to its plants and purchasing organizations. Check whether requisition type ZR maps to purchase order type ZP.
- **Change impact**. Open the purchasing package and look up references to `ZMM_COMMON`. The 18 main programs in the demo give IT a list to review with the business before deciding what to test.
- **Technology transfer**. Have client IT repeat the consultant’s query and record the steps, snapshot date, result and owner. The application selects tables and fields for ECC 6.0 or S/4HANA. Availability depends on the services, fields and authorizations in each SAP installation.

## Run from source

1. On 64-bit Windows, install Python 3.10 or later with Tcl/Tk. The desktop application uses the Python standard library.
2. Extract the entire source archive and double-click **Blueprint Query.bat**. Enter authorized SAP connection details in the local setup dialog. Leave the sample credentials in `ADT.example.ini` blank.
   - **SMICM** → **Goto → Services** (Shift+F1). In Active Services, read **Service Name/Port** on the HTTPS row. Enter the HTTPS host and port only. For example, `https://sap.example.com:44300` uses the sample port `44300`. For proxy access, ask SAP Basis for the external URL.
   - **SICF** → Enter `DEFAULT_HOST` in Virtual Host and press F8. Follow `default_host → sap → bc → adt` (ABAP Development Tools). Check that `/sap/bc/adt` and its parent nodes are active. If inactive or inaccessible, contact SAP Basis. The first-run guide only explains the checks. It does not probe ports or activate services.
3. Choose the logon language, certificate verification and snapshot masking settings. Save and wait for the first capture. You can then query offline. The interface and SAP logon languages are independent. Both support Traditional Chinese, English, Japanese and Simplified Chinese.

<details>
<summary>SAP connection guide · SMICM and SICF screenshots</summary>

Click an image during initial setup to enlarge it. On small screens, select **View guide**. To revisit the three screenshots, choose **Connection settings → View guide** in the sidebar or **View guide** in the Windows editor. Press Esc to return without losing your entries. The guide uses local files and does not sign in to SAP or change your settings. Check the actual service status in SAP GUI.

**SMICM** · Select Services and check the HTTPS port.

![Services in the Goto menu](../assets/smicm-services.png) ![HTTPS with example port 44300](../assets/smicm-https.png)

**SICF** · Locate ABAP Development Tools in the service tree.

![The sap, bc and adt nodes under default_host](../assets/sicf-adt.png)

</details>

[Four-minute video with Traditional Chinese subtitles](https://youtu.be/bYBY81MYlzM) · [Request the English PDF](https://blueprint-query-demo.pages.dev/?lang=en&action=pdf) · [Technology transfer](https://blueprint-query-demo.pages.dev/?lang=en&action=transfer)

## License and author

**Blueprint Query｜Created by Anderson**

Under the [license](../../LICENSE), enterprise IT teams and SAP consultants can use the tool at no charge for day-to-day queries and project handovers. Keep `Created by Anderson` visible in the interface, exported lists and documentation. Removing attribution, white-labeling and repackaging for resale are prohibited.

[Anderson Chen on LinkedIn](https://www.linkedin.com/in/anderson-chen-28b84181/) · [Email](mailto:anderson.chen.work@gmail.com)
