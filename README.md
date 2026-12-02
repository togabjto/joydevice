# Joy-Con(L) PC左手デバイス化システム

Nintendo Switch の Joy-Con（左）を、PC用の左手デバイス（ショートカット専用コントローラー）として使うためのシステムです。Macでのみ動作確認しております．joycon2は非対応です。joyconはパソコンにbluetoothした後にswich本体に戻した場合、再度パソコンに接続する際bluetooth接続を削除する必要があります。

## ディレクトリ構成

```
joydevice/
├── main.py                     # 入力検知＋アクション実行のエントリポイント
├── requirements.txt
├── config/
│   ├── settings.json           # ボタン/スティック選択に割り当てたショートカット（Web UIから編集）
│   └── joycon_map.json         # Joy-Conの生ボタン/軸インデックスの対応表（要キャリブレーション）
├── core/
│   ├── config_manager.py       # 設定スキーマの一元管理・読み書き
│   ├── joycon_listener.py      # 入力検知プログラム (pygame)
│   ├── oshi_ring.py            # 「スティック選択」(ZLホールド+スティック8方向) の状態管理
│   ├── action_dispatcher.py    # アクション実行モジュール
│   └── shortcut_executor.py    # pynputによるキー送出（クロスプラットフォーム）
├── web/
│   ├── server.py                # Web UI設定サーバー (Flask)
│   ├── templates/index.html
│   └── static/{css,js}/
├── tools/
│   └── calibrate.py             # 実機のボタン/軸インデックスを調べる対話ツール
└── bridge/
    ├── rumble.py                 # Joy-Conの振動(ランブル)処理
    └── notify_hook.py            # Claude Codeのhookから呼ばれるエントリポイント
```

## セットアップ

```bash
pip install -r requirements.txt
```

Joy-Con(L) を Bluetooth でペアリングし、OSがジョイスティックとして認識していることを確認してください。

## 1. キャリブレーション（初回のみ）

OS・ドライバによって pygame が返すボタン/軸のインデックスが異なるため、初回は以下を実行して
`config/joycon_map.json` を生成してください。

```bash
python tools/calibrate.py
```

画面の指示に従って各ボタン・スティックの方向を押し/倒しながら Enter を押していくと、
自動的にマッピングが保存されます。

## 2. 起動

```bash
# 入力検知＋アクション実行のみ
python main.py

# 設定Webサーバーも同時に起動（推奨）
python main.py --web
```

`--web` を付けた場合、ブラウザで `http://localhost:5001` を開くと設定UIにアクセスできます。
（macOSでは5000番ポートを「AirPlayレシーバー」が使っていて、`localhost:5000` を開くと 403 エラーになることがあるため、
このシステムは標準で5001番を使います。変えたい場合は `--port 番号` で指定できます。）
Web UI上での変更は `config/settings.json` に保存され、`main.py` 側は自動的に再読込します
（再起動不要）。

Web UIだけを別プロセスで動かしたい場合は次のように起動できます。

```bash
python -m web.server
```

### バックグラウンド起動（コピペ用）

ターミナルを占有せず、裏でサーバー（入力検知 + Web UI）を動かします。
ログは `/tmp/joydevice.log`、PIDは `/tmp/joydevice.pid` に保存されます。

**起動**（すでに起動中なら一度止めてから再起動）

```bash
cd /Users/UserName/Documents/Desktop/5semseter/claude/joydevice && pip install -q -r requirements.txt && { [ -f /tmp/joydevice.pid ] && kill -9 "$(cat /tmp/joydevice.pid)" 2>/dev/null; sleep 1; nohup python3 main.py --web > /tmp/joydevice.log 2>&1 & echo $! > /tmp/joydevice.pid; sleep 3; echo "起動しました (PID $(cat /tmp/joydevice.pid)) → http://localhost:5001"; }
```

**状態確認・ログ表示**

```bash
ps -p "$(cat /tmp/joydevice.pid)" && tail -n 30 /tmp/joydevice.log
```

**停止**

```bash
kill -9 "$(cat /tmp/joydevice.pid)" && rm -f /tmp/joydevice.pid && echo 停止しました
```

Web UIだけを裏で動かしたい場合は、起動コマンドの `python3 main.py --web` を
`python3 -m web.server` に置き換えてください。

## Web設定画面の使い方

`http://localhost:5001` を開くと、ボタンごとの割り当てを画面から設定できます。
保存した内容は `config/settings.json` に書き込まれ、起動中の `main.py` が自動で読み直します（再起動は不要です）。

### 画面の見方

![Web設定画面（全体）](docs/images/web-ui-main.png)

- **左: ボタン割り当て** — Joy-Con(L) の絵の上のボタンをクリックすると、そのボタンの編集画面が開きます。
  黄色の枠が付いているボタンは、すでに何かが割り当てられています。マウスを乗せると割り当て内容が見えます。
- **右: スティック選択** — ZL を押しながらスティックを倒した方向に、それぞれ別の動作を割り当てます。
  「貼付: …」と表示されている方向は、テキストの貼り付けが割り当てられています。
- **「4方向」「8方向」ボタン** — スティック選択の方向数を切り替えます。選んでいる方が黄色になります（上の画面は4方向）。
  4方向では斜めに倒しても上下左右のどれかに振り分けられ、8方向に戻すと斜めに割り当てた内容もそのまま使えます。
- **接続状態** — スティック選択の下に、Joy-Con の接続状態（接続中/未接続）と、接続中のときだけ振動できるかどうかが表示されます。
- **STICK の「カーソル切替」** — スティック押し込みに、後述のカーソル移動モードの切り替えが割り当てられている状態です。

### 編集画面

![編集画面](docs/images/web-ui-modal.png)

ボタンをクリックすると開く画面です（上の例は「SL」。⌘+Shift+Tab が割り当てられています）。

| 項目 | 説明 |
| --- | --- |
| ラベル（メモ） | 自分用のメモです。動作には影響しません（例: 「音量アップ」）。 |
| 割り当てキー | 「キーを記録」を押してから、割り当てたいキーを同時押しで押すと記録されます。「クリア」で消せます。 |
| クリックを追加 | 左クリック / 右クリック / 中クリック / ダブルクリックを、キーの代わり（または組み合わせ）として割り当てます。クリックは1つだけ選べ、別のものを押すと置き換わります。今のカーソル位置でクリックされます。 |
| 貼り付けテキスト | 入力すると、上のキーよりこちらが優先され、文章がまとめて貼り付けられます。 |
| 動作（スティック押し込みのみ） | 「カーソル切り替え（専用）」と「ショートカット（自由に設定）」を選べます。 |

たとえば `cmd` を記録してから「左クリック」を追加すると、⌘+クリックになります。

### カーソル移動モード

スティック押し込みを押すたびに、スティックでマウスカーソルを動かすモードがオン/オフされます。

- オンの間、スティックの倒し具合に応じてカーソルが動きます（大きく倒すほど速くなります）。
- `ZL` を押している間はスティック選択が優先され、カーソルは止まります。
- 速度は `core/cursor_mover.py` の `MAX_SPEED_PX_PER_S` で調整できます。
- マウスの操作にも、キー送出と同じ macOS のアクセシビリティ権限が必要です。

## 3. スティック選択について

`ZL` を押している間だけ「スティック選択モード」になり、左スティックを倒した8方向
（上/右上/右/右下/下/左下/左/左上）それぞれに独立したショートカットを割り当てられます。

- `ZL` を押してから一度もスティックを倒さずに離した場合は、`ZL` 単体に割り当てたアクションが実行されます。
- `ZL` を押している間にいずれかの方向へスティックを倒すと、その方向のアクションが実行されます
  （中央へ戻してから別方向へ倒すと、その方向のアクションも発火します）。

## 4. Claude Codeの状態をJoy-Conの振動で通知する (bridge/)

Claude Codeのhooks機能を使って、作業開始・許可待ち・応答完了のタイミングでJoy-Conを
振動させる仕組みが `bridge/` にある。設定・検証状況・トラブルシューティングは
[`bridge/README.md`](bridge/README.md) を参照。

**振動が来ない場合は、[`bridge/DEBUGGING.md`](bridge/DEBUGGING.md) のデバッグガイドを参照してください。**

## 拡張のしかた

- 新しいキー名を `core/shortcut_executor.py` の `SPECIAL_KEYS` / `MEDIA_KEYS` に追加すれば、
  Web UIのキー記録機能・設定ファイルからそのまま利用できます。
- 新しい入力スロットを増やしたい場合は `core/config_manager.py` の `BUTTON_SLOTS` /
  `RING_DIRECTIONS` / `DISPLAY_NAMES` にエントリを追加し、`config/joycon_map.json` に
  対応するハードウェアマッピングを追加するだけで、Web UI・ディスパッチャ双方に反映されます。
