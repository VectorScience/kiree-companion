using System;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
class Tray : Form
{
    static readonly string BaseDir = AppDomain.CurrentDomain.BaseDirectory;
    static string exe;
    static string Setting(string name)
    {
        return File.ReadAllText(Path.Combine(BaseDir, name)).Trim();
    }
    static void StartDns(Process client)
    {
        string py = Setting("python.path");
        var info = new ProcessStartInfo(py, "-I kiree_doh.py watch " + client.Id) { WorkingDirectory = BaseDir,
                                                                                    UseShellExecute = false,
                                                                                    CreateNoWindow = true };
        Process.Start(info);
    }
    [StructLayout(LayoutKind.Sequential)]
    struct R
    {
        public int l, t, r, b;
    }
    [DllImport("user32.dll")]
    static extern bool GetWindowRect(IntPtr h, out R r);
    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")]
    static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")]
    static extern bool ShowWindowAsync(IntPtr h, int cmd);
    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")]
    static extern bool SetProcessDpiAwarenessContext(IntPtr c);
    [DllImport("dwmapi.dll")]
    static extern int DwmGetWindowAttribute(IntPtr h, int attr, out R r, int size);
    class OwnerWindow : IWin32Window
    {
        public IntPtr Handle { get; set; }
    }
    protected override bool ShowWithoutActivation
    {
        get {
            return true;
        }
    }
    IntPtr h;
    Process p;
    NotifyIcon icon;
    bool hidden;
    System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    static string Request(string action)
    {
        var json = new System.Web.Script.Serialization.JavaScriptSerializer();
        var info = json.Deserialize<System.Collections.Generic.Dictionary<string, int>>(
            System.IO.File.ReadAllText(Path.Combine(Path.GetDirectoryName(exe), "agent.run")));
        var req = (System.Net.HttpWebRequest)System.Net.WebRequest.Create("http://127.0.0.1:" + info["port"] + "/vpn/" +
                                                                          action);
        req.Proxy = null;
        req.AllowAutoRedirect = false;
        req.Timeout = 4000;
        req.ReadWriteTimeout = 4000;
        if (action == "disconnect")
        {
            req.Method = "POST";
            req.ContentLength = 0;
        }
        using (var res = req.GetResponse()) using (var reader = new System.IO.StreamReader(res.GetResponseStream()))
        {
            var data = reader.ReadToEnd();
            return action == "status"
                       ? json.Deserialize<System.Collections.Generic.Dictionary<string, string>>(data)["status"]
                       : "";
        }
    }
    public static bool Disconnect(Func<string, string> call, Action wait)
    {
        bool sent = false;
        for (int i = 0; i < 24; i++)
        {
            string state = call("status");
            if (state == "disconnected")
                return true;
            if (state == "connected" && !sent)
            {
                sent = true;
                call("disconnect");
            }
            wait();
        }
        return false;
    }
    async void Quit(object sender, EventArgs args)
    {
        var item = (ToolStripItem)sender;
        item.Enabled = false;
        item.Text = Label("Disconnecting…", "正在断开并退出…");
        try
        {
            bool ok = await System.Threading.Tasks.Task.Run(() => Disconnect(Request, () => Thread.Sleep(500)));
            if (!ok || Process.GetProcessesByName("kiree-xray").Length != 0)
                throw new Exception(Label("VPN is still connected", "VPN 尚未断开"));
            if (!p.HasExited)
                p.Kill();
            if (!p.WaitForExit(2500))
                throw new Exception(Label("Client is still running", "客户端未退出"));
            timer.Stop();
            icon.Visible = false;
            icon.Dispose();
            Application.ExitThread();
        }
        catch (Exception e)
        {
            item.Enabled = true;
            item.Text = Label("Exit Kiree", "退出 Kiree");
            MessageBox.Show(Label("Disconnect in Kiree and try again.\n", "未能确认安全退出，请先在 Kiree 中断开连接后重试。\n") + e.Message, "Kiree");
        }
    }
    void Restore()
    {
        hidden = false;
        ShowWindowAsync(h, 5);
        SetForegroundWindow(h);
        icon.Visible = true;
    }
    public static Rectangle CloseButton(Rectangle window, Rectangle caption)
    {
        int width = caption.Width / 3;
        if (width < 15 || width > 180 || caption.Height <= 0 || caption.Height > 130 ||
            caption.Left < 0 || caption.Top < 0 || caption.Right > window.Width ||
            caption.Bottom > window.Height)
            return Rectangle.Empty;
        return new Rectangle(window.Left + caption.Right - width, window.Top + caption.Top,
                             width, caption.Height);
    }
    static string Label(string english, string chinese)
    {
        return System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh"
            ? chinese : english;
    }
    void Tick()
    {
        if (p.HasExited)
        {
            icon.Dispose();
            Application.ExitThread();
            return;
        }
        if (hidden)
        {
            if (IsWindowVisible(h) && !IsIconic(h))
            {
                hidden = false;
                icon.Visible = true;
            }
            else
                return;
        }
        R w, c;
        if (!IsWindowVisible(h) || IsIconic(h) || !GetWindowRect(h, out w) ||
            DwmGetWindowAttribute(h, 5, out c, 16) != 0 || c.r <= c.l || c.b <= c.t)
        {
            Hide();
            return;
        }
        // Only cover the rightmost native caption button. Never hook other windows.
        Rectangle button = CloseButton(Rectangle.FromLTRB(w.l, w.t, w.r, w.b),
                                       Rectangle.FromLTRB(c.l, c.t, c.r, c.b));
        if (button.IsEmpty)
        {
            Hide();
            return;
        }
        Bounds = button;
        if (!Visible)
            Show(new OwnerWindow { Handle = h });
    }
    Tray(Process proc, IntPtr hwnd)
    {
        p = proc;
        h = hwnd;
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        Opacity = 0.015;
        Text = "Kiree Tray";
        StartPosition = FormStartPosition.Manual;
        icon = new NotifyIcon { Icon = Icon.ExtractAssociatedIcon(exe), Text = "Kiree" };
        icon.MouseClick += (s, e) =>
        {
            if (e.Button == MouseButtons.Left)
                Restore();
        };
        var menu = new ContextMenuStrip();
        menu.Items.Add(Label("Open Kiree", "打开 Kiree"), null, (s, e) => Restore());
        menu.Items.Add(Label("Restore and disable tray helper", "恢复窗口并停用助手"), null,
                       (s, e) =>
                       {
                           Restore();
                           icon.Dispose();
                           Application.ExitThread();
                       });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(Label("Exit Kiree", "退出 Kiree"), null, Quit);
        icon.ContextMenuStrip = menu;
        icon.Visible = true;
        MouseUp += (s, e) =>
        {
            if (e.Button != MouseButtons.Left)
                return;
            Hide();
            icon.Visible = true;
            hidden = true;
            ShowWindowAsync(h, 0);
        };
        timer.Interval = 75;
        timer.Tick += (s, e) => Tick();
        timer.Start();
    }
    [STAThread]
    static void Main(string[] args)
    {
        try
        {
            Run(args);
        }
        catch (Exception e)
        {
            MessageBox.Show(e.Message, "Kiree Companion");
        }
    }
    static void Run(string[] args)
    {
        exe = Setting("kiree.path");
        if (!File.Exists(exe) || !File.Exists(Setting("python.path")))
            throw new FileNotFoundException(Label("Kiree or Python is missing. Reinstall Companion.", "找不到 Kiree 或 Python，请重新安装助手。"));
        foreach (var key in new[] { "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY" })
            Environment.SetEnvironmentVariable(key, null);
        Environment.SetEnvironmentVariable("NO_PROXY", "localhost,127.0.0.1,::1");
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        using (var gate = new Mutex(false, @"Local\KireeCompanion.Tray"))
        {
            if (!gate.WaitOne(0))
            {
                EventWaitHandle ev;
                if (EventWaitHandle.TryOpenExisting(@"Local\KireeCompanion.Show", out ev))
                    ev.Set();
                return;
            }
            using (var signal = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\KireeCompanion.Show"))
            {
                if (Process.GetProcessesByName("kiree").Length == 0)
                    Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = System.IO.Path.GetDirectoryName(exe),
                                                              UseShellExecute = false });
                for (int i = 0; i < 200; i++)
                {
                    foreach (var proc in Process.GetProcessesByName("kiree"))
                    {
                        if (proc.MainWindowHandle == IntPtr.Zero || proc.MainWindowTitle != "Kiree" ||
                            !String.Equals(proc.MainModule.FileName, exe, StringComparison.OrdinalIgnoreCase))
                            continue;
                        StartDns(proc);
                        var tray = new Tray(proc, proc.MainWindowHandle);
                        tray.timer.Tick += (s, e) =>
                        {
                            if (signal.WaitOne(0))
                                tray.Restore();
                        };
                        if (args.Length == 1 && args[0] == "--hidden")
                        {
                            tray.hidden = true;
                            ShowWindowAsync(tray.h, 0);
                        }
                        else
                            tray.Restore();
                        Application.Run();
                        return;
                    }
                    Thread.Sleep(100);
                }
            }
        }
    }
}
