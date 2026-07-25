import { backendRequest } from "./backendApi";

export type ScriptImportResult = {
  filename: string;
  sourceFormat: "txt" | "md" | "docx";
  text: string;
  characterCount: number;
  warnings: string[];
};

export async function convertScriptFile(file: File): Promise<ScriptImportResult> {
  return backendRequest<ScriptImportResult>("/api/script-import/convert", {
    method: "POST",
    body: JSON.stringify({
      filename: file.name,
      dataUrl: await readFileAsDataUrl(file),
    }),
  });
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("文件读取失败。"));
    reader.readAsDataURL(file);
  });
}
