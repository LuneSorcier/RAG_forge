# RAG_forge

> 📝 **This guide is a first draft.** Some details still need a real test on a computer. Each one is marked with 📝. The full list is at the end, under [Information still needed](#information-still-needed).

## Contents

1. [What RAG_forge Is](#1-what-rag_forge-is)
2. [Before You Start](#2-before-you-start)
3. [First-Time Setup and Opening the App](#3-first-time-setup-and-opening-the-app)
4. [How to Use RAG_forge Step by Step](#4-how-to-use-rag_forge-step-by-step)
5. [Fallback Domains](#5-fallback-domains)
6. [Quick Troubleshooting](#6-quick-troubleshooting)
7. [Telegram Fallback Source (Windows)](#7-telegram-fallback-source-windows)
8. [Information still needed](#information-still-needed)

---

## 1. What RAG_forge Is

RAG_forge helps you collect reading material about a topic.

You type a topic. The app looks for articles, papers and books about it on the internet. Each item it finds is called a **source**.

The app saves the sources into a **Knowledge Pack**. A Knowledge Pack is a searchable library that lives on your own computer.

After that, you can search your Knowledge Pack at any time. You do not need internet to search it. The app shows you the passages that match your words. It does not write answers for you.

Everything the app makes stays inside the RAG_forge folder.

You will need:

- A Windows computer.
- An internet connection for the first start, and every time you build a Knowledge Pack.
- Some free time for the first start. 📝 *The exact time has not been measured yet.*

---

## 2. Before You Start

Go through this checklist once. Each item tells you how to check it.

> [!TIP]
> **How to press keys in this guide.**
> - The **Windows key** is the key with the Windows logo. It is near the bottom-left of the keyboard.
> - To **click**, press the left mouse button once. To **right-click**, press the right mouse button once.
> - The **Ctrl** key is at the bottom-left corner of the keyboard.
> - When this guide says **Ctrl + V**, hold down the **Ctrl** key, press **V** once, then let go of both. **Ctrl + A**, **Ctrl + C**, **Ctrl + F** and **Ctrl + S** work the same way.
> - **Enter** is the large key on the right side of the letter keys. **Delete** (sometimes written **Del**) is usually near the top-right of the keyboard.
> - **F2** is a key in the top row of the keyboard.
> - The **Tab** key is on the left side of the keyboard, above **Caps Lock**.
> - This guide uses the word "tab" in two ways. The **Tab** key is a key on the keyboard. A **tab** on a web page is a clickable word near the top of the page (see Section 3.2).

### ☐ 1. The RAG_forge folder is on your computer

A **drive** is a storage area on your computer. Windows names each drive with a letter, like C: or D:.

A **folder** is a place on your computer that holds files. A **file** is one document or program.

This guide assumes the app's folder is at `D:\00_APPS\01_RAG_forge`. That means: drive D:, then the folder `00_APPS`, then the folder `01_RAG_forge`.

If your copy is somewhere else, use that place wherever this guide says `D:\00_APPS\01_RAG_forge`. Section 3.1 shows how to find the folder.

### ☐ 2. Windows 10 or Windows 11

1. Click the **Start** button. It is the Windows logo at the bottom of the screen.
2. Click **Settings**.
3. Click **System**.
4. Scroll down and click **About**.
5. Look under **Windows specifications**. It says Windows 10 or Windows 11.

### ☐ 3. An internet connection

The app downloads and installs its own tools on the first start. You do not need to install them yourself. The only extra program you may want is Ollama, a free AI program (see item 5).

You need internet for the first start, and every time you build a Knowledge Pack. Searching a Knowledge Pack does not need internet.

### ☐ 4. At least 4 GB of free space on drive D:

**GB** (gigabyte) is a unit of storage space. The app's tools take about 2 to 3 GB. The rest leaves room for your Knowledge Packs.

1. Hold the **Windows key** and press **E**. A window called **File Explorer** opens. File Explorer is the Windows program that shows your drives, folders and files.
2. In the left column, click **This PC**.
3. Find the drive whose name ends in **(D:)**.
4. Under it, read the line that says how many GB are free.

If your RAG_forge folder is on another drive, check that drive instead.

### ☐ 5. An AI service (strongly recommended)

An **AI service** is a program that helps the app plan its search and sort what it finds.

A **model** is the specific AI that a service runs. Each model has a name, like `qwen2.5:14b`.

Without an AI service, the app still works. It then uses a simpler plan and sorts sources by matching words only.

Choose one option:

- **Option A: Ollama.** It is free and runs on your own computer. Install it from https://ollama.com. Then follow Ollama's instructions to download the model named `qwen2.5:14b`. The app uses that model by default.
- **Option B: an online service.** The app supports OpenAI, Gemini and OpenRouter. You need an account with the service. You also need two things from it:
  - The **API key**. An API key is a long secret password the service gives you.
  - The name of the model you want to use.

### ☐ 6. Show file name endings

Do this now. It prevents mistakes later.

A **file name ending** (also called an extension) is the part after the last dot, like `.bat` or `.txt`. Windows hides it unless you turn it on. Follow the steps for the Windows version you found in item 2.

On Windows 11:

1. Hold the **Windows key** and press **E**.
2. Click **View** at the top of the window.
3. Point to **Show**.
4. Click **File name extensions**. A check mark appears next to it.

On Windows 10:

1. Hold the **Windows key** and press **E**.
2. Click the **View** tab at the top of the window.
3. Click the box **File name extensions** so a check mark appears.

You should see: a check mark next to **File name extensions**. To check it worked, come back here after you open the RAG_forge folder in Section 3.1. You should see the file `run.bat`, not just `run`. (`run.bat` is the file you double-click to start the app.)

📝 *Menu names here are in English. If your Windows uses another language, the words will look different.*

---

## 3. First-Time Setup and Opening the App

### 3.1 Find the RAG_forge folder

A **folder** is a place on your computer that holds files. A **file** is one document or program.

**File Explorer** is the Windows program that shows your folders and files.

1. Hold the **Windows key** and press **E**. Then let go of both.
   - You should see: File Explorer opens.
2. In the left column, click **This PC**.
   - You should see: a list of drives, such as **(C:)** and **(D:)**.
3. **Double-click** the drive whose name ends in **(D:)**. To double-click, press the left mouse button twice, quickly.
   - You should see: a folder named `00_APPS`.
4. Double-click `00_APPS`.
5. Double-click `01_RAG_forge`.
   - You should see: folders named `config`, `knowledge-bases` and `modules`, and a file named `run.bat`.

Keep this window open. You will use it again.

### 3.2 Start the app for the first time

1. Double-click `run.bat`. Do not use `run.sh` or `run.command`. Those are for Mac and Linux computers.
   - You should see: a black window opens. This is a **terminal window**. It shows messages from the app as plain text.
   - If the black window closes right away, see [Section 6](#6-quick-troubleshooting).
2. A blue box saying **Windows protected your PC** may appear. If it does, click **More info**, then click **Run anyway**. Only do this if you trust where your copy of RAG_forge came from.
   - 📝 *Whether this box appears depends on how the folder got onto your computer.*
3. Wait, and do not close the black window. The first start downloads the app's tools and the files it needs to read text. Many lines of text will scroll past. This is normal.
   - 📝 *How long this takes has not been measured yet.*
4. On the first start, the black window also shows a short checklist. Each line starts with a number and the word `OK` or `MISSING`.
   - For example: `6. MISSING ai_service: AI service reachable. Fix: start Ollama or run: rag-forge init to choose another AI service`
   - A line with `MISSING ai_service` is normal at this point. You connect the AI service in [3.3](#33-connect-the-ai-service-only-once). You can ignore the `rag-forge init` part.
5. When the app is ready, the black window shows a line like this:

   ```
   RAG Forge is running at http://127.0.0.1:8765/?token=...
   ```

   `127.0.0.1` means "this computer". The number after it is usually `8765`. The part after `token=` is a long secret code, like a one-time password. It changes every time you start the app. Do not share it.
6. Your **browser** opens by itself. A browser is the program you use to visit websites, such as Edge or Chrome.
   - You should see: a page titled **RAG Forge**, with four tabs near the top: **Setup**, **Sources**, **Build** and **Search**.
   - A **tab** here is a clickable word near the top of the page. Clicking it switches what the page shows.
7. Look at the browser's **address bar**. That is the long box at the very top of the browser that shows the web address. The long secret code has disappeared. This is normal. The page remembers it.

> [!IMPORTANT]
> Keep the black window open while you use the app. If you close it, the app stops.

If the browser does not open by itself, see [Section 6](#6-quick-troubleshooting).

### 3.3 Connect the AI service (only once)

1. In the browser, click the **Setup** tab.
   - You should see: **AI service**, **Base URL (custom only)**, **Model**, **API key** and a **Save** button.
2. Click the box under **AI service**. A list of choices drops down. Click your service:
   - Choose **Local AI (Ollama)** if you installed Ollama.
   - Choose **OpenAI**, **Gemini** or **OpenRouter** if you use an online service.
   - Skip **Custom**. It is for experts who run their own AI server.
3. If you chose **Local AI (Ollama)**:
   1. Leave **Model** empty. The app will use `qwen2.5:14b`.
   2. Leave **API key** empty.
4. If you chose an online service:
   1. Click in **Model**. Type the model name from your service.
   2. On your service's website, copy your API key. To copy, point the mouse at the start of the key, hold the left mouse button, drag to the end of the key, and let go. Then press **Ctrl + C**.
   3. Click in **API key**. Press **Ctrl + V** to paste the key.
5. Leave **Base URL (custom only)** empty. It is only used with the **Custom** choice.
6. Click **Save**.
   - You should see one of these messages:
     - `Saved. The AI service answered.` Everything is working.
     - `Saved. The AI service did not answer yet.` Your choice was saved, but the service did not reply. See [Section 6](#6-quick-troubleshooting).
     - `Not saved. Check the AI service, address and model.` Something is missing. See [Section 6](#6-quick-troubleshooting).

After a successful save, the Setup page looks like this:

![The Setup page after saving. AI service is set to Gemini, the Model box is filled in, the API key shows as dots, and the message "Saved. The AI service answered." appears under the Save button.](docs/images/setup-page.png)

*The model name in this picture is only an example. Use the model name from your own service.*

The Setup page does not show your earlier choice when you come back to it. Your settings are still saved.

### 3.4 Open the app on another day

1. Open the RAG_forge folder. The steps are in [3.1](#31-find-the-rag_forge-folder).
2. Double-click `run.bat`.
3. Wait for the browser to open. This is much faster than the first time.
   - You should see: the **RAG Forge** page with the **Setup**, **Sources**, **Build** and **Search** tabs.

Start the app only once. If two black windows are open, close both. Then start again with one double-click on `run.bat`.

### 3.5 Close the app

1. In the browser, close the RAG Forge page. Click the small **X** on its tab at the very top of the browser.
2. In the black window, click the **X** in the top-right corner.
   - You should see: the black window disappears. The app has stopped.

---

## 4. How to Use RAG_forge Step by Step

The app searches a fixed list of 13 websites and services. They include OpenAlex, Crossref, arXiv, PubMed, Open Library, Internet Archive, Wikipedia and 6 more. These are the **pre-set sources**. You do not need to set them up.

### 4.1 Build a Knowledge Pack

1. If the app is not open yet, start it ([3.4](#34-open-the-app-on-another-day)). Wait for the **RAG Forge** page. If it is already open, skip this step.
2. Click the **Build** tab.
   - You should see: **Topic**, **Contact email**, **Depth**, **Data**, **Review-Plan Mode**, **Search Languages** and a **Build** button.

   ![The Build page. Topic shows "Offline Hybrid RAG", Depth shows "Standard", Data shows "Real sources", Review-Plan Mode is unticked, all Search Languages are ticked, and a Saved packs list with Resume buttons is below.](docs/images/build-page.png)

   *When the page opens, Depth is set to Standard and every language is ticked. The packs under Saved packs in this picture are samples. This picture was taken before the **Contact email** box was added, so the box is not shown.* 📝

3. Click in the **Topic** box. Press **Ctrl + A** to select all the text in it. Then press **Delete**. This removes the sample text `Offline Hybrid RAG`.
   - You should see: the **Topic** box is empty.
4. Type your topic. For example: `solar panel recycling`
   - **Contact email** (optional): the box under **Topic** asks for your email address. You can leave it empty.
   - Two free services the app uses, OpenAlex and Unpaywall, work better when you give an email. Unpaywall helps the app find free copies of papers. Without an email, the app skips Unpaywall.
   - The app does not save this address. If you want to use it, type it again each time you click **Build** or **Resume**.
   - If the address is not valid, the build does not start. The browser or the app shows a short warning. Fix the address, or clear the box.
5. Click the **Depth** box and choose **Quick**. Depth sets how many sources the app tries to save:
   - **Quick:** about 15 sources.
   - **Standard:** about 40 sources.
   - **Deep:** about 100 sources.
   - **Mariana Deep:** about 250 sources.

   **Quick** is best for your first try. The app also plans a few spare sources, in case some fail. So the number of planned sources can be higher than these numbers.
6. Leave **Data** on **Real sources**. The two **Demo** choices only practise with made-up examples.
7. Leave **Review-Plan Mode** unticked for now. To tick or untick a box, click it once.
   - When it is ticked, the build stops after planning. It shows its list of sources under **Review-Plan**. You can untick the ones you don't want. Then you click **Confirm** to continue.
8. Look under **Search Languages**. All boxes are ticked at the start. Each box has a short language code, such as `en` for English. Untick any language you don't want.
9. Click **Build**.
   - You should see:
     - A progress bar.
     - A status line under the progress bar. It starts with `Stage:` and a word that changes as the app works. For each source, it changes from `download` to `extract` to `store`. The stage words are:
       - `plan`: the app decides what to search for.
       - `harvest`: it searches the pre-set sources.
       - `rank`: it sorts what it found.
       - `review`: only in Review-Plan Mode. The app waits for you.
       - `download`, `extract` and `store`: for each source, the app downloads the file, reads the text out of it, and saves it into your Knowledge Pack.
       - `finish`: the build is ending.
     - A growing list of finished sources. Each line looks like `Source 3: <title of the source> - committed`. The last word tells you what happened:
       - `committed` means the source was saved.
       - `rejected`, `skipped_unavailable`, `deferred_human` and `failed` mean it was not saved.
     - A **Cancel** button. Click it if you want to stop.
10. Wait until a line starts with `Finished:`. For example:

    ```
    Finished: completed. Saved 12 of 15 sources.
    ```

    The word after `Finished:` tells you what happened:
    - `completed`: the build finished.
    - `partial_with_errors`: the build finished, but some sources had errors.
    - `paused_for_review`: Review-Plan Mode is ticked. The list of sources is shown under **Review-Plan**. Untick any you don't want, then click **Confirm** to continue.
    - `failed`: the build stopped. A short reason follows. See [Section 6](#6-quick-troubleshooting).
    - `cancelled`: you clicked **Cancel**.
11. Look under **Saved packs**. Your new pack appears with its number of sources and a **Resume** button. **Resume** continues a build that stopped before it was done.

If a box titled **Operator action required** appears, a website wants you to sign in or prove you are human. You will not see this box in the steps above, because Review-Plan Mode is unticked there. It can appear when Review-Plan Mode is ticked and the app is using your fallback domains ([Section 5](#5-fallback-domains)).

1. Find **the app's browser** window. It opens as a new window, separate from your normal browser. (Section 5 explains it: it is hidden in normal builds and visible in Review-Plan Mode.)
2. Sign in, or complete the check, inside the app's browser window. The box also shows a link to the page. Do not use the link. Signing in through your normal browser does not help.
3. In the box, click **Done**. Or click **Skip** to leave that source out.

You have 5 minutes each time the box appears (with the sample settings). If you don't answer in time, the app leaves that source for later. If you click **Done** but the page still needs you, the box appears again. It can appear several times for one source, because the app checks each page it opens. If you click **Skip**, that source is marked as not available.

### 4.2 Search your Knowledge Pack

1. Click the **Search** tab.
2. Click the **Pack** box. Choose your pack. It shows the pack's title and a short name in brackets.
   - You may already see a few sample packs in the list. You can ignore them.

   ![The Search page. The Pack box shows "Offline Hybrid RAG (demo-offline-hybrid-rag)", the Query box is empty, and the Search button is below it.](docs/images/search-page.png)

   *This picture shows a sample pack. The short name in brackets is the name of the pack's folder.*

3. Click in the **Query** box. Type a few words or a question. For example: `cost of recycling`
4. Click **Search**.
   - You should see: a line like `8 result(s)`, then a numbered list.
   - Each result shows the source title, the page number, a score and a short passage.
   - A higher score means a closer match. The app shows up to 8 results.

Search only looks inside the pack you chose. It never goes back to the internet.

---

## 5. Fallback Domains

> [!TIP]
> Prefer a Windows Telegram bot or group fallback instead of browser-driven fallback websites? See [Section 7: Telegram Fallback Source (Windows)](#7-telegram-fallback-source-windows). You can set it up from the **Sources** tab without installing the hidden Chromium browser.

### 5.1 What fallback domains do

A **domain** is a website's name, like `example.org`. A **web address** is the full link to a page, and it starts with `https://`. The app needs full web addresses, not bare names.

Sometimes the app finds a good source but cannot download it. All of its normal download links fail, or it has none.

That is when fallback domains help:

1. The app opens your fallback websites in a **hidden browser**. A hidden browser is a separate web browser that the app controls by itself, without showing a window. In Review-Plan Mode, it opens as a visible window instead, so you can help it. This guide calls it **the app's browser**.
2. It types the source's DOI, ISBN or title into the website's search box. A **DOI** is the ID number most research papers have. An **ISBN** is the ID number of a book.
3. If the website shows a download link, the app downloads the file.

The app tries your websites in this order:

1. Your main website.
2. Your backup websites, from top to bottom.
3. The websites in your extra backup list, if you made one.

> [!WARNING]
> **What fallback domains do NOT do.** Sometimes the pre-set sources find nothing at all. The build then ends with `Planning, harvest and ranking found no sources for this topic`. Fallback domains are **not** used in that case. They only help download sources the app has already found. For that message, see [Section 6](#6-quick-troubleshooting).

Only add websites you are allowed to use.

In this guide, `config\` means "inside the `config` folder of RAG_forge".

The app expects each website to have a search box and a download link. It looks for them using the descriptions in the file `config\selectors.yaml`. If your website is built differently, the app may not find them. Changing that file is not covered in this guide.

### 5.2 Where you type them

You type fallback domains into **settings files**. A settings file is a small text file. The app reads it at the start of every build. None of the app's pages has a box for this.

- `config\extended_sources_config.yaml` holds your main website and its backups. You need this file.
- `config\extended_sources_mirrors.txt` is an extra backup list. It is added to every fallback website you switch on. This file is optional.

Neither file exists yet. You will create them below, starting from a sample file that comes with the app.

### 5.3 Create the main settings file

1. Open the RAG_forge folder in File Explorer ([3.1](#31-find-the-rag_forge-folder)).
2. Double-click the `config` folder.
   - You should see: a file named `extended_sources_config.example.yaml`.
3. Click that file **once** to select it.
4. Press **Ctrl + C** to copy it. Nothing seems to happen. That is normal.
5. Press **Ctrl + V** to paste it.
   - You should see: a new file named `extended_sources_config.example - Copy.yaml`.
   - 📝 *The word "Copy" may be different if your Windows uses another language.*
6. Click the new file once. Press **F2**. The name becomes editable.
7. Press **Ctrl + A to select the whole name**, including the ending. Then press **Delete**. (You can see the ending only if you did item 6 in Section 2.)
   - You should see: the whole name highlighted in blue after **Ctrl + A**. After **Delete**, the name box is empty.
8. Type exactly: `extended_sources_config.yaml`
9. Press **Enter**. Windows may ask if you really want to change the file name ending (extension). If it does, click **Yes**.
   - You should see: a file named exactly `extended_sources_config.yaml`.

### 5.4 Open the file in Notepad

**Notepad** is the simple text editor that comes with Windows.

1. **Right-click** `extended_sources_config.yaml`. To right-click, press the right mouse button once. Do not double-click the file. That may open a different program.
   - You should see: a menu of choices.
2. Click **Open with**.
3. Click **Notepad**. If you don't see it, click **Choose another app** first. Then click **Notepad**.
   - You should see: the text of the file, inside Notepad.
   - 📝 *These menu words have not been checked on every Windows version.*

### 5.5 Type your fallback domains

A **block** is a name line, such as `academic_portal:`, plus all the lines under it that start with more spaces.

The file has two blocks for websites:

- `academic_portal` searches a website by DOI. It only helps with sources that have a DOI.
- `aggregated_library` searches a website by the source's title. It can help with any source.

Pick the block that fits your website. The example below uses `academic_portal`.

**Before.** This is the sample text as it comes with the app:

```yaml
schema_version: "1.0"
enabled: false
request_delay_seconds:
  min: 3.0
  max: 7.0
health_check_timeout_seconds: 10
human_handoff_timeout_seconds: 300
mirrors_file: "config/extended_sources_mirrors.txt"
sources:
  academic_portal:
    enabled: false
    adapter: "academic_portal"
    base_url: "https://<your-mirror-domain>.com"
    fallback_urls:
      - "https://<your-secondary-mirror-domain>.com"
    supported_identifiers:
      - "doi"
  aggregated_library:
    enabled: false
    adapter: "aggregated_library"
    base_url: "https://<your-library-mirror-domain>.com"
    fallback_urls:
      - "https://<your-secondary-library-domain>.com"
    supported_identifiers:
      - "title"
      - "isbn"
      - "doi"
```

**After.** These addresses are made up. Put your own website addresses in their place.

```yaml
schema_version: "1.0"
enabled: true
request_delay_seconds:
  min: 3.0
  max: 7.0
health_check_timeout_seconds: 10
human_handoff_timeout_seconds: 300
mirrors_file: "config/extended_sources_mirrors.txt"
sources:
  academic_portal:
    enabled: true
    adapter: "academic_portal"
    base_url: "https://main-site.example"
    fallback_urls:
      - "https://backup-one.example"
      - "https://backup-two.example"
    supported_identifiers:
      - "doi"
  aggregated_library:
    enabled: false
    adapter: "aggregated_library"
    base_url: "https://<your-library-mirror-domain>.com"
    fallback_urls:
      - "https://<your-secondary-library-domain>.com"
    supported_identifiers:
      - "title"
      - "isbn"
      - "doi"
```

Addresses that end in `.example` are not real websites. They only show the format.

Notepad does not show spaces clearly. To change a word, click just before its first letter, then type. Do not touch the spaces in front of it.

Make these changes one at a time:

1. Find the line `enabled: false` near the top of the file. It is the second line, and it has no spaces in front of it. Change it to `enabled: true`. This switches fallback on.
2. In the block you picked, find its own `enabled: false` line. It is the first line under the block's name, and it has 4 spaces in front of it. Change it to `enabled: true`. Change only this one block. If you are not sure which block to pick, use `aggregated_library`, because it can help with any source.
3. On the `base_url` line of that block, replace everything between the quotes with your main website's address. Keep the quotes.
4. Under `fallback_urls:` there is one sample line that starts with `- "https://<`. Replace the address between its quotes with your first backup website. For each extra backup website, click at the very end of that line and press **Enter**. Then type 6 spaces, a dash, a space, and the address inside quotes, so it lines up exactly with the line above.
5. Have no backup websites? Leave the sample line as it is. The app skips any address that contains `<`.
6. Leave the block you are not using at `enabled: false`.
7. Press **Ctrl + S** to save.
8. Close Notepad.

Check your file against this list:

- ☐ Every address starts with `https://`. An address like `example.com` without it does not work.
- ☐ No `<` or `>` is left in an address you want to use. The app ignores any address that contains `<`.
- ☐ Only spaces are used. Never press the **Tab** key.
- ☐ The spaces at the start of each line are exactly as they were. These spaces show which lines belong together.
- ☐ Every address has quotes around it.
- ☐ The `mirrors_file` line is unchanged. It uses `/` instead of `\`. Leave it like that.
- ☐ `base_url` is a real address. Backup websites are only used when the main website is filled in.

### 5.6 Optional: make the extra backup list

Use this if you want extra backup websites added to every fallback website you switched on.

1. Click **Start**. A menu opens. Start typing `Notepad` right away. The word appears in a search box. Press **Enter**.
   - You should see: an empty Notepad window.
2. Type one full web address per line. Lines that start with `#` are notes, and the app ignores them. For example (made-up addresses):

   ```
   # extra backup websites, one per line
   https://backup-three.example
   https://backup-four.example
   ```

3. Click **File** at the top-left of Notepad, then **Save As**. A **Save As** window opens.
4. In the left column of that window, click **This PC**. Then double-click **(D:)**, then `00_APPS`, then `01_RAG_forge`, then `config`. If your RAG_forge folder is on another drive, open that drive instead.
5. Find the box **Save as type**, under **File name**. Choose **All files (\*.\*)**.
6. Find the box **Encoding**, near the **Save** button. Choose **UTF-8**. Encoding is the way Notepad stores letters. The app needs UTF-8.
7. In **File name**, type exactly: `extended_sources_mirrors.txt`
8. Click **Save**.
   - You should see: the file `extended_sources_mirrors.txt` in the `config` folder.

### 5.7 Install the hidden browser (only once)

The app needs its hidden browser to visit your fallback websites. You install it once.

Do 5.3 to 5.5 first. This step installs the hidden browser only if your settings file is saved with both `enabled` lines set to `true` and a real `base_url`. Otherwise it skips the browser without telling you.

1. If the app is running, close its black window.
2. In File Explorer, open the RAG_forge folder.
3. Click once on the address bar at the top of File Explorer. That is the bar showing the folder's location. The text inside it becomes selected.
4. While the address bar text is still selected, type `cmd` and press **Enter**. `cmd` is the name of the Windows terminal program.
   - You should see: a black window. Its last line shows `D:\00_APPS\01_RAG_forge>`.
5. Click once inside the black window. Type this, then press **Enter**:

   ```
   run.bat provision
   ```

6. Wait. Text scrolls past. When the last line shows `D:\00_APPS\01_RAG_forge>` again, it has finished.
7. Leave this window open. Go to 5.8 to check that it worked.

### 5.8 Check that the app accepted your settings

1. In the same black window, type this, then press **Enter**:

   ```
   run.bat doctor
   ```

2. Wait for the line `status: completed`. If it never appears, see [Section 6](#6-quick-troubleshooting).
3. Look for a line that contains the word `browser`:
   - `OK browser: automation browser for extended access` means the app accepted your main settings file, and the hidden browser is installed.
   - `MISSING browser: automation browser for extended access` (followed by a fix that mentions `run.bat m12 install-browser`) means the hidden browser is missing. Do [5.7](#57-install-the-hidden-browser-only-once) again.
   - `MISSING browser: extended access settings are invalid` means your settings file has a mistake. This line does not say where. Common causes are a Tab, a missing quote, or wrong spaces at the start of a line. Go back to the checklist in [5.5](#55-type-your-fallback-domains).
   - **No line with `browser` at all** means fallback is still switched off. Check that the `enabled` line near the top, and the `enabled` line in your block, both say `true`. Check that `base_url` holds a real address.
4. Close the black window by clicking its **X**.

📝 *This check has not been run yet with real fallback websites.*

### 5.9 Use the fallback domains

You don't need to press any special button. The app reads your settings at the start of every build.

1. Start the app ([3.4](#34-open-the-app-on-another-day)).
2. Build a Knowledge Pack, as in [4.1](#41-build-a-knowledge-pack).
3. At the start, the app checks your websites. If one of them does not answer, the message line on the Build page briefly shows `Check config/extended_sources_config.yaml`. The app then moves on to the next website in your list.
   - Later messages replace this one quickly. The log file keeps it ([5.10](#510-check-that-the-fallback-domains-worked)).
4. During the build, some sources may fail to download in the normal way. For each one, the app tries your websites in the hidden browser. This is slower. The app waits a few seconds between pages: 3 to 7 seconds with the sample settings.
5. A website may ask you to sign in or prove you are human. What happens next depends on Review-Plan Mode:
   - **Review-Plan Mode unticked:** the app leaves that source for later. The final message says how many sources need a human sign-in. If the pack was first built with Review-Plan Mode ticked, **Resume** keeps using Review-Plan Mode, even if the box is unticked.
   - **Review-Plan Mode ticked:** the app's browser window is visible. When a sign-in is needed, the Build page shows **Operator action required** and the message `Sign in or complete the check in the visible browser window, then answer done`. Sign in inside that browser window, not through the link. Then click **Done**. Or click **Skip**. You have 5 minutes each time (with the sample settings).

### 5.10 Check that the fallback domains worked

The proof is in the app's **log file**. A log file is the app's diary. It writes down everything the app does. The `app-runtime-logs` folder appears after the first start.

1. After your build has finished, open the RAG_forge folder in File Explorer.
2. Double-click the `app-runtime-logs` folder.
3. Double-click the folder with the newest date. Its name looks like `2026-12-13`.
   - The folder date follows world time (UTC). In the evening, it can be one day ahead of your clock.
   - The app writes into the folder of the day it was **started**. If you don't find a `-web-` file in the newest folder, try the folder before it.
4. Show the dates next to the files:
   - On Windows 11: click **View**, then **Details**.
   - On Windows 10: click the **View** tab, then **Details**.
5. Click the **Date modified** column header until the newest file is at the top.
6. Find the newest file whose name contains `-web-`. That is the diary of the app you just used.
7. Right-click that file. Click **Open with**, then **Notepad**.
8. Press **Ctrl + F**. A **Find** box opens.
9. Search for each of these, one at a time. Click **Find Next** to jump to each match.
   - `extended_access_built`: on that line, look for `"sources":`. If the number after it is 1 or more, the app is using your fallback websites.
   - `endpoint_healthy`: this line shows the web address that answered.
   - `"channel": "extended_access"` (type the quotes too): find it on a line that also says `artifact_staged`. That means a source was downloaded through your fallback websites.

Checklist:

- ☐ `run.bat doctor` shows `OK browser`.
- ☐ `extended_access_built` shows `"sources":` with 1 or more.
- ☐ At least one `artifact_staged` line shows `"channel": "extended_access"`.

If every source downloaded normally, you will not find `"channel": "extended_access"`. That is not an error. Fallback was simply not needed.

If you cannot find `extended_access_built` at all, fallback was off for that build, or your settings file has a mistake. Run `run.bat doctor` ([5.8](#58-check-that-the-app-accepted-your-settings)).

If `extended_access_built` shows `"sources": 0`, none of your websites answered, the hidden browser is missing, or `config\selectors.yaml` has no matching description. Run `run.bat doctor` ([5.8](#58-check-that-the-app-accepted-your-settings)). Then check your addresses in [5.5](#55-type-your-fallback-domains).

📝 *These log checks have not been tried yet with real fallback websites.*

---

## 6. Quick Troubleshooting

**To open a black window in the RAG_forge folder:**

1. Open the RAG_forge folder in File Explorer ([3.1](#31-find-the-rag_forge-folder)).
2. Click once on the address bar at the top of File Explorer. The text inside it becomes selected.
3. Type `cmd` and press **Enter**.
   - You should see: a black window. Its last line shows `D:\00_APPS\01_RAG_forge>`.
4. Click once inside the black window before you type in it.

| What you see | What it means | What to do |
|---|---|---|
| The black window opens and closes right away. | Something stopped the app from starting. Most often, the first-start download failed because the internet was off. | Connect to the internet. Open a black window in the RAG_forge folder. Type `run.bat` and press **Enter**. The window now stays open. The last lines say what went wrong. If the app opens but builds fail, use the `run.bat doctor` rows below. |
| The black window says `RAG Forge is running at ...`, but no browser opened. | The app could not open your browser. | Point the mouse at the start of `http`. Hold the left mouse button and drag to the end of the line. Let go. The text is now highlighted. Right-click to copy. In your browser, click the address bar, press **Ctrl + V**, then **Enter**. 📝 |
| **Build** or **Search** says `Request refused`. The **Pack** list is empty. Or **Setup** says `Not saved...` right after you start. | The page lost its secret code. This happens if you typed the address yourself, or if the app was restarted. | Close the browser tab. Close the black window. Start again with `run.bat`. Use the page that opens by itself. |
| `Saved. The AI service did not answer yet.` | Ollama is not running, or the online key is wrong. | To start Ollama: click **Start**, type `Ollama`, press **Enter**. For an online service, paste your key again. Then click **Save**. |
| `Not saved. Check the AI service, address and model.` | For an online service, **Model** is empty. For **Custom**, **Base URL** is empty. | Fill in the empty box. Click **Save**. |
| Two black windows are open. | The app was started twice. | Close both black windows. Start again with one double-click on `run.bat`. |
| `No free port between 8765 and 8775` | All the app's ports are in use. A **port** is a numbered door on your computer that the app uses for its page. Usually, many copies of the app are open. | Close every black window. Start again with one double-click on `run.bat`. If it still fails, restart the computer. |
| `This pack already exists. Use resume to continue it.` | You already built this topic. | Under **Saved packs**, click **Resume** next to it. Or type a different topic. |
| `Planning, harvest and ranking found no sources for this topic` | The pre-set sources found nothing. Fallback domains do **not** help here. | Use broader or simpler words. Tick more languages. Choose a bigger **Depth**. |
| A build ends with `failed` right after it starts. | Something the app needs may be missing. | Open a black window in the RAG_forge folder. Type `run.bat doctor` and press **Enter**. Look for lines with `MISSING`. Use the rows below. |
| `run.bat doctor` shows `MISSING embedding_model` or `MISSING ocr_models` | The files the app needs to read and compare text did not download completely. | Connect to the internet. Open a black window in the RAG_forge folder. Type `run.bat provision` and press **Enter**. Wait until it finishes. A plain `run.bat` does not retry these downloads. |
| `run.bat doctor` shows `MISSING ai_service` | The AI service did not answer. | Start Ollama (see above). Or choose another service on the **Setup** page ([3.3](#33-connect-the-ai-service-only-once)). |
| `run.bat doctor` shows `MISSING browser` and mentions `install-browser` | The hidden browser is not installed. | Do [5.7](#57-install-the-hidden-browser-only-once). |
| `status: completed` never appears after `run.bat doctor` or `run.bat provision`. | The command is still working, or it stopped. | Wait a few minutes. If nothing changes, close the window and try again. If it still fails, see "Still stuck?" below. |
| `Lost the connection to the build. You can start it again.` | The black window was closed, or the app stopped. | Start the app again. Under **Saved packs**, click **Resume**. |
| `... sources need a human sign-in. Resume in Review-Plan Mode to retry.` | A website wanted you to sign in. | Tick **Review-Plan Mode**. Click **Resume** next to your pack. When **Operator action required** appears, sign in inside the app's browser window, then click **Done**. |
| `Check config/extended_sources_config.yaml:` followed by more text, at the start of a build | Your fallback settings file has a mistake. Fallback is off for this build. The text may say `near line` and a number. Count lines from the top of the file. Check that line and the line above it. | Go through the checklist in [5.5](#55-type-your-fallback-domains). Then run `run.bat doctor` ([5.8](#58-check-that-the-app-accepted-your-settings)). |
| `Check config/extended_sources_config.yaml` with nothing after it | One of your fallback websites did not answer, or the hidden browser is missing. | Run `run.bat doctor` ([5.8](#58-check-that-the-app-accepted-your-settings)). If it shows `OK browser`, check that website's address. |
| `contact_email must be a valid email address (for example, name@example.org)` (it may start with `Value error,`) | The address in the **Contact email** box is not a valid email address. | Fix the address, or clear the box. Then click **Build** again. |
| Search shows `0 result(s)` | Nothing in this pack matches your words. | Try other words. Check that you chose the right **Pack**. |
| The browser says the page can't be reached. | The app is not running. | Check that the black window is still open. If not, double-click `run.bat`. |

Still stuck?

1. Copy the last 20 lines from the black window. Point the mouse at the start of the first of those lines. Hold the left mouse button and drag to the end of the last line. Let go, then right-click to copy. 📝
2. Find the newest file in the `app-runtime-logs` folder ([5.10](#510-check-that-the-fallback-domains-worked)).
3. Send both to the person helping you. For example, paste the lines into an email and attach the file.

---

## 7. Telegram Fallback Source (Windows)

### 7.1 What it is

RAG_forge includes an optional Windows-only **Telegram fallback source** (`telegram_docs`) that queries your configured 1-on-1 Telegram bots (and optional group chats) over MTProto using your own Telegram user account via Telethon. When normal open download links fail for a discovered source, the pipeline falls back to Telegram using the source's DOI, ISBN-13, or title (+ first author), validates the returned PDF/EPUB/DJVU/MOBI file, and hands a local copy to staging without requiring Playwright or Chromium.

### 7.2 Per-PC encrypted storage (never in `config/secrets.env` or git)

- Configure credentials (`api_id`, `api_hash`, E.164 phone number), primary/backup bot or group handles, and session sign-in from the **Sources** tab (`/settings/sources/telegram`) in the local Web UI.
- `api_hash` and the Telethon session string are encrypted at rest with **Windows DPAPI** (`CryptProtectData`) inside `var\settings\telegram.json`, with file permissions restricted to your current Windows user via `icacls`.
- Telegram credentials, phone numbers, handles, and session strings are **never** stored in `config\secrets.env` and **never** committed to git (`var/` is gitignored). Each Windows PC signs in separately.
- Saving from the **Sources** tab atomically writes `config\extended_sources_config.yaml` (enabling `telegram_docs` and switching legacy browser fallback entries to `enabled: false` without deleting them) and ensures `config\selectors.local.yaml` contains an empty `telegram_docs: {}` block.

### 7.3 Single-session caveat, limits, and cache

- **Single-session lock:** `var\telegram.lock` allows only one active Telegram MTProto session per workspace at a time. Do not run a Web UI login/test, a pipeline build using Telegram, and a CLI `rag-forge-tg` command simultaneously; overlapping Web UI actions return `HTTP 409`, overlapping CLI commands exit `1`, and overlapping pipeline builds skip Telegram best-effort rather than competing for the same Telegram session.
- **Best-effort & rate ceiling:** `telegram_docs` runs with `best_effort: true` (misses, captchas, or unconfigured/signed-out sessions never crash a build). Queries are paced to at least **8 seconds** between requests to the same target and capped at **40 queries per build run**, with bounded `FloodWait` handling and automatic skip of targets that stop replying twice in a row.
- **7-day local cache:** Downloaded documents are saved under `var\incoming\` and indexed in `var\telegram_cache.db` for **7 days** (reusing verified local files with zero repeat bot requests). Staging copies files into `.staging\` so cleanup never deletes cached files in `var\incoming\`.

### 7.4 Headless CLI (`rag-forge-tg`)

Every operation available on `/settings/sources/telegram` is also available from a terminal using the exact same encrypted store, lock, cache, and config:

```powershell
uv run rag-forge-tg login
uv run rag-forge-tg whoami
uv run rag-forge-tg test
uv run rag-forge-tg send "10.1038/nature12373"
```

- `login`: prompts for missing credentials (`api_hash` and optional 2FA password via hidden `getpass` input), saves DPAPI-encrypted `var\settings\telegram.json`, and syncs `config\extended_sources_config.yaml`.
- `whoami`: validates the saved session live against Telegram and prints only the masked phone, `sha256:` session fingerprint, and configured targets.
- `test`: probes the primary handle and prints exact status, latency in ms, and display name.
- `send "<query>"`: auto-detects DOI, ISBN, or title, checks `var\telegram_cache.db` first, downloads into `var\incoming\`, and prints the verified path, byte size, and SHA-256.

### 7.5 Opt-in live Telegram test

All default `pytest` and `rag-forge-gate` runs stay strictly offline and skip live Telegram tests. After signing in on your Windows PC, you can run the opt-in live smoke test manually:

```powershell
$env:RAG_FORGE_LIVE_TELEGRAM='1'
uv run pytest -m live_telegram
Remove-Item Env:RAG_FORGE_LIVE_TELEGRAM
```

For architectural rationale (DPAPI storage, M11 local-file staging seam, and Playwright coexistence/rollback), see [ADR-0006](docs/adr/0006-windows-telegram-mtproto-fallback-dpapi-and-local-staging.md).

---

## Information still needed

The parts of this guide marked with 📝 need these facts. When they are known, the guide can be finished.

1. **How long the first start takes.** Time a first start on a computer that has never run the app. *(Sections 1 and 3.2)*
2. **Whether the "Windows protected your PC" box appears.** It depends on how readers get the folder, for example as a ZIP file downloaded from the internet. *(Section 3.2)*
3. **Menu words on Windows 10, Windows 11 and non-English Windows.** This covers the View menu, **Open with**, the "Copy" file name and the **Date modified** column. *(Sections 2, 5.3, 5.4 and 5.10)*
4. **How to copy text from the black window.** Confirm that selecting the text and right-clicking copies it. *(Section 6)*
5. **A real build with real sources.** Confirm that the messages in Section 4 appear in the order described. *(Section 4.1)*
6. **A real fallback test with your own websites.** Confirm the `run.bat doctor` browser line and the log file entries. *(Sections 5.8 to 5.10)*
7. **A new Build page screenshot.** The picture in Section 4.1 does not show the new **Contact email** box. Replace `docs/images/build-page.png` with a new screenshot. *(Section 4.1)*
