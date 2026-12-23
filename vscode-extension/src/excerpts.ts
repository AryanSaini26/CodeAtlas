import { execFile } from "node:child_process";
import * as vscode from "vscode";

// Only execute a user-selected local installation in a trusted workspace.
export async function showExcerpts(
  context: vscode.ExtensionContext,
): Promise<void> {
  if (!vscode.workspace.isTrusted) {
    vscode.window.showWarningMessage(
      "Trust this workspace before using a local search tool.",
    );
    return;
  }
  const roots = (vscode.workspace.workspaceFolders ?? []).filter(
    (f) => f.uri.scheme === "file",
  );
  if (!roots.length) return;
  const selected = vscode.window.activeTextEditor;
  const query = await vscode.window.showInputBox({
    prompt: "Describe a bug or paste a traceback. Searches committed sources.",
    value: selected?.document.getText(selected.selection).slice(0, 500),
  });
  if (!query?.trim()) return;
  const script = await vscode.window.showOpenDialog({
    title: "Choose your Stratum tools/workspace_search.py",
    canSelectMany: false,
    filters: { Python: ["py"] },
  });
  if (!script?.length || !script[0].fsPath.endsWith("workspace_search.py"))
    return;
  await vscode.workspace.fs.createDirectory(context.globalStorageUri);
  const db = vscode.Uri.joinPath(
    context.globalStorageUri,
    "excerpts.sqlite",
  ).fsPath;
  const args = [
    "-I",
    script[0].fsPath,
    "--adaptive",
    "--signal",
    "both",
    "--context-bytes",
    "8192",
    "--db",
    db,
    "--",
    query,
    ...roots.map((f) => f.uri.fsPath),
  ];
  // Isolated mode ignores PYTHONPATH, so explicitly expose the chosen tools directory.
  args.splice(
    0,
    2,
    "-I",
    "-c",
    "import runpy,sys,os;sys.argv.pop(0);d=os.path.dirname(sys.argv[0]);sys.path[:0]=[d,os.path.join(d,'..','src')];runpy.run_path(sys.argv[0],run_name='__main__')",
    script[0].fsPath,
  );
  const output = await vscode.window.withProgress(
    {
      location: vscode.ProgressLocation.Notification,
      title: "Packing committed source excerpts",
    },
    () =>
      new Promise<string>((resolve, reject) => {
        execFile(
          "python3",
          args,
          { timeout: 60000, maxBuffer: 65536 },
          (error, stdout, stderr) =>
            error ? reject(new Error(stderr.slice(-500))) : resolve(stdout),
        );
      }),
  );
  const doc = await vscode.workspace.openTextDocument({
    language: "json",
    content: JSON.stringify(JSON.parse(output), null, 2),
  });
  await vscode.window.showTextDocument(doc, { preview: true });
}
