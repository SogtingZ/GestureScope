# Gesture Scope 组员同步指南

## 第一次拿到项目

只需要运行的同学打开 [项目主页](https://github.com/SogtingZ/GestureScope)，确认分支为 main，点击 Code → Download ZIP，解压到新目录。以后每次更新都要重新下载。保留旧目录及 .data 中的实验数据，避免覆盖。

要一起改代码的同学建议安装 [GitHub Desktop](https://desktop.github.com/)，用自己的 GitHub 账号登录。由仓库所有者在仓库 Settings → Collaborators 邀请成员。成员接受邀请后，在 Desktop 选择 File → Clone repository → URL，粘贴下面的地址并选择一个空目录。没有写权限时可以先 Fork 到自己的账号，克隆自己的副本，最后向原项目提交 Pull Request。

```text
https://github.com/SogtingZ/GestureScope.git
```

Windows 安装 Python 3.10 或更新版本并保留 py 启动器。打开克隆目录，双击 windows/install_windows.bat，首次安装后用 windows/start_gesture_scope.bat 启动。实物串口和烧录请在连接板卡的电脑上运行。

## 每次开始前

1. 关闭旧版网页后台，保存 Arduino IDE 文件。Desktop 中检查 Changes，把未提交的个人改动先保存到自己的分支。
2. 切到 main，点击 Fetch origin，若显示 Pull origin 就点击拉取。同步后检查 History 最上面的提交是否与 GitHub main 相同。
3. 依赖有变化时再次运行安装脚本。启动网页后按 Ctrl+F5。核对左下角版本、设备与固件中的目录，以及实时观测的初始化记录。更新网页不会更新板卡。
4. 使用「纯观测」新建新版副本，再选择正确 COM 口编译和烧录。已有预设副本保留旧代码，后续不会自动跟随仓库。

## 如何把改动交给组长

1. 从最新 main 点 Current branch → New branch，起名如 fix/xyz-lin。每个任务一个分支。
2. **确认编辑目录**。网页新建的预设在数据目录中，Git 不追踪。要协作，请点「回到项目原稿」，确认路径是本次克隆的 firmware/GestureScopeTelemetry。也可把副本中需要的修改逐项合并回原稿。默认 HID 保持 0，positionOnly 保持 false。
3. 在仓库根目录打开 PowerShell。改过固件时重新生成构建号，检查编译。改网页时安装 Node.js 并重建预编译资源。根据改动运行相应命令。

```powershell
py -3 tools/prepare_build_info.py
npm ci --prefix frontend
npm run build --prefix frontend
git add -f backend/gesture_scope/static
```

4. 在 Changes 逐项看差异。源码、对应 build_info.h 和网页重新构建的资源需要一起交付。不要提交 .data、密钥、个人路径、实验记录或大压缩包。填 Summary，点 Commit to 当前分支，再点 Publish branch 或 Push origin。
5. 点击 Create Pull Request，目标选 SogtingZ/GestureScope 的 main。写明修改原因、板型、固件编号、测试步骤、结果及未验证项。组长审查并合并后，其他人再切回 main 拉取。只提交本地 commit 或只推到个人分支，其他人更新 main 都看不到。
6. 遇到冲突先保留两边源码，请负责同一文件的同学一起核对。先合并源码再重新生成构建头和网页资源。不要强制推送。

参考 [GitHub Desktop 同步文档](https://docs.github.com/en/desktop/working-with-your-remote-repository-on-github-or-github-enterprise/syncing-your-branch-in-github-desktop)。
