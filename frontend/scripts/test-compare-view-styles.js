#!/usr/bin/env node

/**
 * SafeCut Compare View Video Sizing Static Style Assertion / Regression Test.
 * This script audits front-end React files to guarantee that video frames inside
 * comparison views or default video player configurations use "object-contain" (fit Mode)
 * and never "object-cover" (fill Mode) by default.
 */

const fs = require("fs");
const path = require("path");

const COMPONENT_DIR = path.join(__dirname, "..", "src");

function auditFile(filePath) {
  const content = fs.readFileSync(filePath, "utf-8");
  const fileName = path.basename(filePath);

  // 1. Audit VideoPlayer.tsx side-by-side view configuration
  if (fileName === "VideoPlayer.tsx") {
    console.log(`Checking ${fileName}...`);
    
    // Check if Compare mode defaults to object-contain/fitMode: "fit"
    const sideBySideBlockIndex = content.indexOf("side_by_side");
    if (sideBySideBlockIndex === -1) {
      throw new Error("FAIL: Side-by-side mode section not found in VideoPlayer.tsx!");
    }

    if (content.includes('fitMode="fill"') && content.indexOf('label="Original"') > -1) {
      throw new Error("FAIL: Original video frame inside Compare View is set to fill (cover) mode!");
    }

    if (content.includes('fitMode="fill"') && content.indexOf('label="SafeCut"') > -1) {
      throw new Error("FAIL: SafeCut video frame inside Compare View is set to fill (cover) mode!");
    }

    // Ensure it uses SafeCutVideoFrame
    if (!content.includes("<SafeCutVideoFrame")) {
      throw new Error("FAIL: VideoPlayer.tsx is not using SafeCutVideoFrame component for comparison!");
    }

    console.log("✅ VideoPlayer.tsx style assertion PASSED.");
  }

  // 2. Audit SafeCutVideoFrame.tsx default fitMode
  if (fileName === "SafeCutVideoFrame.tsx") {
    console.log(`Checking ${fileName}...`);
    
    // Should default to fit (object-contain)
    if (!content.includes('fitMode = "fit"')) {
      throw new Error("FAIL: SafeCutVideoFrame fitMode must default to 'fit' (contain) mode!");
    }

    if (!content.includes('"object-contain"')) {
      throw new Error("FAIL: SafeCutVideoFrame must support 'object-contain' style!");
    }

    console.log("✅ SafeCutVideoFrame.tsx style assertion PASSED.");
  }
}

function traverseAndAudit(dir) {
  if (!fs.existsSync(dir)) return;
  const list = fs.readdirSync(dir);
  for (const item of list) {
    const fullPath = path.join(dir, item);
    const stat = fs.statSync(fullPath);
    if (stat.isDirectory()) {
      traverseAndAudit(fullPath);
    } else if (stat.isFile() && (item.endsWith(".tsx") || item.endsWith(".ts"))) {
      auditFile(fullPath);
    }
  }
}

try {
  console.log("🚀 Starting SafeCut Video Sizing Regression Style Assertions...");
  traverseAndAudit(COMPONENT_DIR);
  console.log("\n✨ ALL FRONTEND VIDEO STYLE ASSERTIONS PASSED SUCCESSFULLY! ✨");
  process.exit(0);
} catch (error) {
  console.error("\n❌ STYLE REGRESSION TEST FAILED!");
  console.error(error.message);
  process.exit(1);
}
