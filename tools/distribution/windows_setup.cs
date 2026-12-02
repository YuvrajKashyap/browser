// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyProduct("Browsr")]
[assembly: AssemblyTitle("Install Browsr")]
internal static class Setup {
    // ProcessStartInfo.ArgumentList is unavailable in the Windows .NET Framework.
    static string Quote(string s) {
        var result = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in s) {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') result.Append('\\', slashes * 2 + 1);
            else result.Append('\\', slashes);
            result.Append(c);
            slashes = 0;
        }
        return result.Append('\\', slashes * 2).Append('"').ToString();
    }

    static int Install(string[] args) {
        var directory = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "BrowsrSetup-" + Guid.NewGuid().ToString("N")));
        string prefix = directory.FullName + Path.DirectorySeparatorChar;
        try {
            using (var payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("Browsr.zip"))
            using (var zip = new ZipArchive(payload, ZipArchiveMode.Read)) {
                foreach (var member in zip.Entries) {
                    if (!member.FullName.StartsWith("Browsr/", StringComparison.Ordinal) || member.FullName.Contains(":"))
                        throw new InvalidDataException("Unexpected package member");
                    string dest = Path.GetFullPath(Path.Combine(directory.FullName, member.FullName));
                    if (!dest.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Invalid package path");
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    using (var input = member.Open())
                    using (var output = new FileStream(dest, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                        input.CopyTo(output);
                }
            }
            string root = Path.Combine(directory.FullName, "Browsr");
            var start = new ProcessStartInfo {
                FileName = Path.Combine(root, @"runtime\arc-importer\pythonw.exe"),
                Arguments = "-I -B " + Quote(Path.Combine(root, @"setup\install_download.py")) +
                    " --quiet " + String.Join(" ", args.Select(Quote)),
                WorkingDirectory = root,
                UseShellExecute = false
            };
            using (var process = Process.Start(start)) {
                process.WaitForExit();
                return process.ExitCode;
            }
        } finally {
            directory.Delete(true);
        }
    }

    [STAThread]
    static int Main(string[] args) {
        bool quiet = args.Contains("--quiet");
        try {
            if (quiet) return Install(args);
            Application.EnableVisualStyles();
            if (MessageBox.Show("Install Browsr for this Windows account?", "Install Browsr",
                MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return 0;
            using (var form = new Form()) {
                form.Text = "Installing Browsr";
                form.StartPosition = FormStartPosition.CenterScreen;
                form.FormBorderStyle = FormBorderStyle.FixedDialog;
                form.ControlBox = false;
                form.Width = 370;
                form.Height = 105;
                var progress = new ProgressBar {Style = ProgressBarStyle.Marquee, Dock = DockStyle.Fill};
                form.Padding = new Padding(18);
                form.Controls.Add(progress);
                int code = 1;
                Exception failure = null;
                form.Shown += async (sender, e) => {
                    try { code = await Task.Run(() => Install(args)); }
                    catch (Exception error) { failure = error; }
                    finally { form.Close(); }
                };
                Application.Run(form);
                if (failure != null) throw failure;
                if (code != 0) throw new IOException("Installation failed. Check free disk space and run the installer again.");
            }
            MessageBox.Show("Open Start and select Browsr.", "Browsr is installed", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        } catch (Exception error) {
            if (!quiet) MessageBox.Show(error.Message, "Browsr could not be installed", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
