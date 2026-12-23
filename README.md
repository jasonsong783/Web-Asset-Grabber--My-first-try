Web Asset Grabber — User Guide
=================================

【What it does】
Paste a webpage address, and the program will automatically find the images, audio, and video on it, list them for preview, and let you check the items you want and save them to your computer with one click. When saving, formats are automatically standardized:
    Images → .jpg      Audio → .mp3      Video → .mp4
These three formats can be opened directly on computers, phones, TVs, USB drives, projectors, and so on.

New in v2.0: A built-in “universal parsing engine” covering over a thousand websites. It can now recognize most mainstream video/audio/image websites, rather than only ordinary article/image webpages.

<a href="images/computer.png">
  <img src="images/computer.png" width="400" alt="演示截图">
</a>
<a href="images/mobile.jpg">
  <img src="images/mobile.jpg" width="400" alt="演示截图">
</a>

【How to use】
1. Double-click “Web Media Downloader.exe” to open it (the first launch is a little slow; this is normal).
2. Paste a webpage address and click “Scan Webpage”.
3. After the list appears, click a row with the mouse, and the preview area on the right will show:
      · Image → thumbnail
      · Video → a frame from the video (including duration, resolution, and codec)
      · Audio → waveform (including duration and bitrate)
   To preview/listen first, click “Preview / Listen (open with system player)” at the bottom right:
   Images and audio will open as complete files; for video, only the first 30 seconds are captured, so it opens in a few seconds without wasting traffic.
4. Scanned files are unchecked by default. Only the ones you check will be downloaded
   (click the checkbox, or double-click the whole row; you can also use the filters above and “Select images only / Select audio only / Select video only”).
   The “Start Download” button shows “N selected” in real time.
5. Choose the save location (default: Desktop\Web Downloads), click “Start Download”, and when it finishes you can open the folder directly.

【Supported websites】
■ Tested and directly downloadable:
   Bilibili (videos automatically merge video + audio, or you can download MP3 separately), QQ Music (songs + MVs),
   Kugou Music (songs), NetEase Cloud Music, Kuwo Music, Youku, iQIYI, Tencent Video, Weibo, Ximalaya,
   AcFun, Douyin/TikTok, YouTube, Instagram, X (Twitter), Facebook,
   Twitch, Vimeo, Dailymotion, etc., as well as images, audio, and video on various ordinary webpages.

■ Some of these require additional conditions:
   · Douyin, X (Twitter), Instagram, and some Bilibili high-definition content require login information.
     Please follow the method in “Using browser login information” below, check the option, and then scan.
   · For foreign websites such as YouTube, Instagram, X, and TikTok, your network must be able to access them
     (in mainland China, a proxy/VPN is generally required); otherwise, it will show “Cannot connect to this website”.
   · Some content on Tencent Video, iQIYI, and Youku has copyright/region/membership restrictions,
     and the available quality is also limited (generally the free playable quality).

■ Content that requires “login information”:
   Websites such as Douyin, X (Twitter), and Instagram that require an account login to view;
   a very small number of Kugou songs also require it (see “How to use Kugou Music” below).

■ Currently unavailable:
   Migu Music. Its stream retrieval API requires an account signature. The program will clearly show “No content obtained” and will not pretend to succeed. It is recommended to use another platform or search directly for a resource with the same name.

【Using browser login information (optional, off by default)】
For websites such as Douyin, X (Twitter), and Instagram, the video address cannot be seen without logging in. The program provides an option to solve this:
   1. First log in to these websites in the browser you want to use (for example, open Douyin in Edge and watch a few videos).
   2. It is recommended to close that browser first (its data files will be locked while it is running).
   3. Check “Use browser login information (for sites requiring login)” at the top of the program,
      select the browser on the right (edge / chrome / firefox), and confirm the prompt.
Privacy note: When checked, the program only reads the login status (Cookie) for the corresponding website in that browser,
and uses it only for this scan and download; the program will not upload, save separately, or send this information to any third party.
When unchecked, the program does not read browser data at all.

【How to use Kugou Music】
Kugou song links come in several forms, and the program recognizes all of them:
   · https://www.kugou.com/song/#fvk2v39d        ← currently the most common form (# followed by the song ID)
   · https://www.kugou.com/mixsong/fvk2v39d.html ← web version song page
   · https://www.kugou.com/song/#hash=xxxx&album_id=1 （old player page）
How to use: Open the song you want to download in the Kugou webpage, copy the address in the address bar directly into the program, and click “Scan Webpage”.
A list entry “Artist - Song Title.mp3” will appear (Type = Audio, Source = “Kugou Music direct link”). Check it and download; it will be saved as MP3 (generally standard 128 kbps audio quality).

   · Most free songs can be downloaded without logging in (the program automatically reads the song ID, song title, and album information);
   · If a song shows “Kugou did not provide an audio address”, it is membership/copyright restricted;
     just switch to a free song that can be played directly on the webpage;
   · If you want to try again, follow the method in “Sites that require login” below, check “Use browser login information”,
     and scan again with your login status.

【Using Douyin / X and other sites that require login (detailed steps)】
   1. First log in to the website in a browser (for example, the Douyin web version), open the content you want to download, and confirm it plays normally.
   2. [Important] Completely exit the browser (Chrome / Edge locks its login data while running;
      if you do not exit, the program cannot read it). Also exit the icon in the notification area at the bottom-right of the screen.
   3. Open this program, check “Use browser login information (for sites requiring login)”,
      select the browser you just used to log in on the right (edge / chrome / firefox),
      and confirm the explanatory prompt displayed by the program.
   4. Copy the page address of that work, paste it into the program, and scan again.
   5. The corresponding video/audio entry will appear in the list (the source shows which website it is from).
      Check it and download.
   Notes:
   · You can download content that plays normally after login; for membership-only, paid, or copyright-restricted content,
     the API will not provide an address, and the program will state the reason and return code in the log;
   · The program log will show “Browser login information read (N items; ...)”, which means the login status has been read;
   · If it keeps saying login is required, it is most likely because the browser was not completely exited,
     or that browser is not logged in to the website.

【Common reasons for not being able to fetch content】
· The website requires login (check the option above).
· Foreign websites are currently unreachable on your network (a proxy/VPN is required).
· The content is membership-only, paid, region-restricted, or has been removed.
· The API of an individual website has changed (such sites update; the program uses a universal parsing engine,
  and upgrading the engine version in the future will support more sites).
In these cases, the program will explain the reason in the log area below and will not fail silently.

【Sharing with others】
You only need to send this single file, “Web Media Downloader.exe”, to the other person (or copy it to a USB drive).
The other person's computer does not need Python or any player/conversion/parsing software installed; just double-click to use.
The file is about 70 MB because the media conversion engine and universal parsing engine are built in.
It is recommended to transfer it via cloud drive / WeChat file / USB drive. Do not rename it or split it into compressed parts.

【First-run tips】
1. The first launch takes 3–8 seconds (Windows unpacks the built-in components each time; this is normal).
2. If Windows shows “Windows protected your PC”, click “More info” → “Run anyway”
   (this is a self-packaged program and has not purchased a digital signature certificate).
3. Download speed depends on how fast you can access the website; the program itself does not limit speed.

【Please comply】
Please download only content you have the right to save (your own materials, publicly available free resources, or files you are authorized to use),
and respect the websites' terms of use and copyright. Content on Bilibili, Douyin, Tencent Video, iQIYI, QQ Music, NetEase Cloud Music,
YouTube, Instagram, X, and other websites is copyrighted by the respective rights holders. Do not use it for redistribution or commercial purposes.

Technical information: Python 3.13 + Tkinter GUI; requests + BeautifulSoup for webpage fetching;
Pillow for image and thumbnail processing; FFmpeg 7.1 for audio/video conversion, frame capture, and waveforms;
yt-dlp as the universal parsing engine (including 1700+ site parsers); PyInstaller packages it as a single-file exe.
Source file: Web Media Downloader-source.py (can be opened with Notepad or a Python editor).
