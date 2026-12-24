import { execFile } from "node:child_process";
import * as vscode from "vscode";

export async function showExcerpts(): Promise<void> {
  if (!vscode.workspace.isTrusted) {
    void vscode.window.showWarningMessage("Trust this workspace before running Stratum.");
    return;
  }
  const folders = (vscode.workspace.workspaceFolders ?? []).filter(f => f.uri.scheme === "file");
  if (!folders.length) {
    void vscode.window.showInformationMessage("Open a local Git repository to investigate a failure.");
    return;
  }
  const folder = folders.length === 1 ? folders[0] :
    await vscode.window.showWorkspaceFolderPick({ placeHolder: "Choose a local Git repository" });
  if (!folder || folder.uri.scheme !== "file") return;
  const editor = vscode.window.activeTextEditor;
  const selected = editor?.document.getText(editor.selection).trim();
  const report = selected || await vscode.window.showInputBox({
    prompt: "Describe the failure or select a multiline traceback in your editor first.",
    placeHolder: "Example: calculate_total fails after a refund…",
  });
  if (!report?.trim()) return;
  if (Array.from(report).length > 16384) {
    void vscode.window.showWarningMessage("Select at most 16,384 characters from the failure.");
    return;
  }
  try {
    const output = await vscode.window.withProgress({
      location: vscode.ProgressLocation.Notification,
      title: "Stratum · Reading committed Python files",
      cancellable: true,
    }, (_, token) => new Promise<string>((resolve, reject) => {
      const child = execFile("stratum",
        ["investigate", "--repo", folder.uri.fsPath, "--json", "-"],
        { timeout: 60000, maxBuffer: 65536, windowsHide: true },
        (error, stdout, stderr) => {
          subscription.dispose();
          if (token.isCancellationRequested) return resolve("");
          if (error) return reject(new Error(error.code === "ENOENT"
            ? "Install Stratum on PATH and restart VS Code."
            : stderr.slice(-400) || "Check your Git repository and retry with a shorter report."));
          resolve(stdout);
        });
      const subscription = token.onCancellationRequested(() => child.kill());
      // Handle a missing executable or an early exit without an unhandled EPIPE.
      child.stdin?.on("error", () => child.kill());
      child.stdin?.end(report);
    }));
    if (!output) return;
    const doc = await vscode.workspace.openTextDocument({
      language: "json",
      content: JSON.stringify(JSON.parse(output), null, 2),
    });
    await vscode.window.showTextDocument(doc, { preview: true, viewColumn: vscode.ViewColumn.Beside });
  } catch (err) {
    void vscode.window.showErrorMessage(err instanceof Error ? err.message : "Stratum could not run.");
  }
}
