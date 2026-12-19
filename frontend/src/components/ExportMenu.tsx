import * as Menu from "@radix-ui/react-dropdown-menu";
import { ChevronDown, Download, FileDown } from "lucide-react";
import { base } from "@/lib/api";
import type { Run } from "@/lib/types";
export default function ExportMenu({ run }: { run: Run }) {
  return (
    <Menu.Root>
      <Menu.Trigger className="btn">
        <Download />
        Export
        <ChevronDown />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu panel" align="end" sideOffset={8}>
          {Object.entries({
            sarif: "SARIF 2.1.0",
            markdown: "Markdown report",
            patch: "Unified patch",
            semgrep: "Semgrep Rules (.yml)",
            json: "Raw JSON",
          }).map(([fmt, name]) =>
            fmt === "semgrep" &&
            !Object.values(run.semgrep_rules ?? {}).some(
              (r) => r.validation_method,
            ) ? (
              <Menu.Item
                key={fmt}
                disabled
                title="Compile a CI rule from Code & diff first"
              >
                {name} · 0
              </Menu.Item>
            ) : fmt === "patch" && !run.findings.some((f) => f.fix_diff) ? (
              <Menu.Item key={fmt} disabled>
                No patches available
              </Menu.Item>
            ) : (
              <Menu.Item asChild key={fmt}>
                <a
                  href={`${base}/api/runs/${run.run_id}/export/${fmt}`}
                  download
                >
                  <FileDown />
                  {name}
                </a>
              </Menu.Item>
            ),
          )}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
