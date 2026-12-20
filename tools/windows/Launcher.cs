// Relay Windows launcher. Built with the Windows .NET Framework compiler.
// All runtime download locations and SHA-256 digests are embedded at build time.
using System;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Diagnostics;

[assembly: AssemblyTitle("Relay")]
[assembly: AssemblyProduct("Relay")]
[assembly: AssemblyCopyright("Copyright 2026 Adam Braly")]
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]

static class Launcher
{
    static readonly Assembly Program = Assembly.GetExecutingAssembly();

    static string ResourceText(string name)
    {
        using (var reader = new StreamReader(Program.GetManifestResourceStream(name)))
            return reader.ReadToEnd().Trim();
    }

    static void Download(string[] package, string file, Action<long> update, CancellationToken cancel)
    {
        var source = new Uri(package[4]);
        if (source.Scheme != "https" || (source.Host != "www.python.org" && source.Host != "files.pythonhosted.org"))
            throw new InvalidDataException("Unexpected package URL.");
        long expected = long.Parse(package[2]);
        var request = (HttpWebRequest)WebRequest.Create(source);
        request.AllowAutoRedirect = false;
        request.UserAgent = "Relay Windows setup";
        request.Timeout = request.ReadWriteTimeout = 30000;
        using (cancel.Register(request.Abort))
        using (var response = (HttpWebResponse)request.GetResponse())
        using (var input = response.GetResponseStream())
        using (var output = File.Create(file))
        {
            if (response.StatusCode != HttpStatusCode.OK)
                throw new WebException("Unexpected HTTP response from " + source.Host);
            byte[] chunk = new byte[131072];
            int length;
            long next = 0;
            while ((length = input.Read(chunk, 0, chunk.Length)) != 0)
            {
                cancel.ThrowIfCancellationRequested();
                if (output.Length + length > expected)
                    throw new InvalidDataException("Unexpected download size for " + package[0]);
                output.Write(chunk, 0, length);
                if (output.Length >= next)
                {
                    update(output.Length);
                    next = output.Length + 524288;
                }
            }
            if (output.Length != expected)
                throw new WebException("Incomplete download for " + package[0]);
        }
        using (var sha = SHA256.Create())
        using (var input = File.OpenRead(file))
        {
            string actual = BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "").ToLowerInvariant();
            if (actual != package[3])
                throw new InvalidDataException("Verification failed for " + package[0] + ". Nothing was installed.");
        }
    }

    static bool Ready(string directory)
    {
        return File.Exists(Path.Combine(directory, "ready")) &&
               File.Exists(Path.Combine(directory, "pythonw.exe")) &&
               File.Exists(Path.Combine(directory, "app", "run.py"));
    }

    static void Unpack(string archive, string directory, CancellationToken cancel)
    {
        string root = Path.GetFullPath(directory) + Path.DirectorySeparatorChar;
        using (var zip = ZipFile.OpenRead(archive))
        {
            foreach (var entry in zip.Entries)
            {
                cancel.ThrowIfCancellationRequested();
                // Relay uses Qt Widgets. Skip the long QML toolchain and development assets.
                string name = entry.FullName;
                if (entry.Name.Length == 0 || name.StartsWith("PySide6/qml/") ||
                    name.StartsWith("PySide6/include/") || name.StartsWith("PySide6/glue/") ||
                    name.StartsWith("PySide6/typesystems/")) continue;
                string path = Path.GetFullPath(Path.Combine(root, name));
                if (!path.StartsWith(root, StringComparison.OrdinalIgnoreCase) || name.Contains(":"))
                    throw new InvalidDataException("Invalid archive path.");
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                entry.ExtractToFile(path, false);
            }
        }
    }

    public static void Install(string directory, Action<string, int> progress, CancellationToken cancel)
    {
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        var packages = ResourceText("runtime.lock").Split('\n');
        long total = 0, done = 0;
        foreach (var line in packages) total += long.Parse(line.Split('\t')[2]);

        // Publish the directory only after all files have been verified and unpacked.
        string work = Path.Combine(Path.GetDirectoryName(directory), ".tmp-" + Guid.NewGuid().ToString("N").Substring(0, 16));
        Directory.CreateDirectory(work);
        try
        {
            string file = Path.Combine(work, "download.zip");
            foreach (var line in packages)
            {
                string[] package = line.Trim().Split('\t');
                string label = package[0] + " " + package[1];
                for (int attempt = 0; ; attempt++)
                {
                    cancel.ThrowIfCancellationRequested();
                    try
                    {
                        progress("Downloading " + label, (int)(done * 100 / total));
                        Download(package, file, bytes => progress("Downloading " + label,
                            (int)((done + bytes) * 100 / total)), cancel);
                        break;
                    }
                    catch (WebException)
                    {
                        cancel.ThrowIfCancellationRequested();
                        if (attempt == 2) throw;
                        cancel.WaitHandle.WaitOne(1000 * (attempt + 1));
                    }
                }
                done += long.Parse(package[2]);
                cancel.ThrowIfCancellationRequested();
                progress("Unpacking " + label, (int)(done * 100 / total));
                Unpack(file, package[0] == "Python" ? work : Path.Combine(work, "lib"), cancel);
                File.Delete(file);
            }
            using (var stream = Program.GetManifestResourceStream("app.zip"))
            using (var payload = new ZipArchive(stream, ZipArchiveMode.Read))
                payload.ExtractToDirectory(Path.Combine(work, "app"));
            File.WriteAllText(Path.Combine(work, "python314._pth"), "python314.zip\r\n.\r\nlib\r\napp\r\n");
            cancel.ThrowIfCancellationRequested();
            File.WriteAllText(Path.Combine(work, "ready"), ResourceText("build.id"));
            if (!Ready(work)) throw new InvalidDataException("Incomplete runtime.");
            if (!Ready(directory)) Directory.Move(work, directory);
        }
        finally
        {
            if (Directory.Exists(work)) Directory.Delete(work, true);
        }
    }

    [STAThread]
    static int Main(string[] args)
    {
        AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling", false);
        AppContext.SetSwitch("Switch.System.IO.BlockLongPaths", false);
        bool check = args.Length == 1 && args[0] == "--self-test";
        try
        {
            string root = check ? Path.Combine(Path.GetTempPath(), "Relay-check")
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Relay");
            string directory = Path.Combine(root, "runtime", ResourceText("build.id"));
            if (!Ready(directory))
            {
                if (check)
                    Install(directory, (msg, pct) => {}, CancellationToken.None);
                else
                {
                    Application.EnableVisualStyles();
                    Application.SetCompatibleTextRenderingDefault(false);
                    using (var setup = new SetupWindow(directory))
                        if (setup.ShowDialog() != DialogResult.OK) return 0;
                }
            }
            var start = new ProcessStartInfo(Path.Combine(directory, "pythonw.exe"),
                "-B app\\run.py" + (check ? " --self-test" : ""));
            start.WorkingDirectory = directory;
            start.UseShellExecute = false;
            using (var child = Process.Start(start))
            {
                child.WaitForExit();
                if (!check && child.ExitCode != 0)
                    throw new Exception("Relay could not start. Check the setup folder:\n" + directory);
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            if (check) File.WriteAllText("relay-setup-check.log", error.ToString());
            else MessageBox.Show(error.Message, "Relay", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

sealed class SetupWindow : Form
{
    readonly Button start = new Button();
    readonly Button cancel = new Button();
    readonly Label status = new Label();
    readonly ProgressBar bar = new ProgressBar();
    readonly string directory;
    CancellationTokenSource running;

    public SetupWindow(string path)
    {
        directory = path;
        Text = "Relay";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Font = new Font("Segoe UI", 10);
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        ClientSize = new Size(480, 262);
        BackColor = Color.FromArgb(22, 23, 28);
        ForeColor = Color.WhiteSmoke;
        var title = new Label { Text = "Set up Relay", Font = new Font(Font.FontFamily, 16, FontStyle.Bold) };
        title.SetBounds(23, 19, 420, 35);
        var note = new Label { Text = "Relay downloads Python and its libraries from Python.org and PyPI for this Windows account. The first download is about 137 MB. No administrator access is needed." };
        note.SetBounds(25, 65, 430, 73);
        status.SetBounds(25, 143, 430, 24);
        status.ForeColor = Color.FromArgb(192, 185, 227);
        status.Text = "Ready to download";
        bar.SetBounds(26, 172, 428, 9);
        cancel.Text = "Cancel";
        cancel.SetBounds(212, 202, 92, 36);
        cancel.FlatStyle = FlatStyle.Flat;
        cancel.FlatAppearance.BorderSize = 0;
        cancel.Click += (s, e) => Close();
        start.Text = "Set up and open";
        start.SetBounds(312, 202, 142, 36);
        start.BackColor = Color.FromArgb(172, 152, 255);
        start.ForeColor = Color.FromArgb(22, 23, 28);
        start.FlatStyle = FlatStyle.Flat;
        start.FlatAppearance.BorderSize = 0;
        start.Click += Run;
        AcceptButton = start;
        CancelButton = cancel;
        Controls.AddRange(new Control[] { title, note, status, bar, cancel, start });
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (running != null)
        {
            e.Cancel = true;
            running.Cancel();
            cancel.Enabled = false;
            status.Text = "Cancelling…";
        }
        base.OnFormClosing(e);
    }

    async void Run(object sender, EventArgs e)
    {
        start.Enabled = false;
        bool success = false;
        running = new CancellationTokenSource();
        try
        {
            await Task.Run(() => Launcher.Install(directory, (label, percent) =>
                BeginInvoke((Action)(() => {
                    if (running == null || running.IsCancellationRequested) return;
                    status.Text = label + "   " + percent + "%";
                    bar.Value = percent;
                })), running.Token));
            success = true;
        }
        catch (OperationCanceledException) {}
        catch (Exception error)
        {
            if (!running.IsCancellationRequested)
            {
                MessageBox.Show(this, error.Message, "Relay setup", MessageBoxButtons.OK, MessageBoxIcon.Error);
                status.Text = "Check your connection and try again.";
                start.Text = "Retry";
                start.Enabled = true;
            }
        }
        finally
        {
            bool cancelled = running.IsCancellationRequested;
            running.Dispose();
            running = null;
            if (cancelled) Close();
            else if (success) DialogResult = DialogResult.OK;
        }
    }
}
