// Per-CI pipeline snippet builders. Each one takes the selected project
// (with optional branch_rules) + the backend API base URL and returns a
// paste-ready config string. Keep each output INDEPENDENT of the others —
// users should be able to copy any single block and drop it into their
// repo without extra wiring.

const nameSlug = (s) =>
  (s || "qassist")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "") || "qassist";

// --- GitHub Actions -----------------------------------------------------
export function buildGithubWorkflow({ project, apiBase }) {
  const pid = project?.id || "<project_id>";
  const name = project?.name || "project";
  const rules = Array.isArray(project?.branch_rules) ? project.branch_rules : [];

  const caseStmts = rules.length
    ? rules
        .map((r) => {
          const pat = (r.pattern || "*").replace(/'/g, "");
          const plan = r.plan_id ? `PLAN_ID='${r.plan_id}'` : `PLAN_ID=''`;
          const env = r.env_id ? `ENV_ID='${r.env_id}'` : `ENV_ID=''`;
          return `            ${pat}) ${plan}; ${env} ;;`;
        })
        .join("\n")
    : `            # no branch rules configured — uses active plan`;

  return `# Greenlight — CI/CD for ${name}
# Project: ${pid}
name: QA · ${name}

on:
  pull_request:
  workflow_dispatch:

jobs:
  qassist:
    name: Greenlight regression
    runs-on: ubuntu-latest
    steps:
      - name: Resolve plan for branch
        id: pick
        run: |
          BRANCH="\${{ github.event.pull_request.head.ref || github.ref_name }}"
          PLAN_ID=''
          ENV_ID=''
          case "$BRANCH" in
${caseStmts}
          esac
          echo "branch=$BRANCH"     >> "$GITHUB_OUTPUT"
          echo "plan_id=$PLAN_ID"   >> "$GITHUB_OUTPUT"
          echo "env_id=$ENV_ID"     >> "$GITHUB_OUTPUT"

      - name: Trigger Greenlight run
        id: trigger
        run: |
          BRANCH="\${{ steps.pick.outputs.branch }}"
          PLAN_ID="\${{ steps.pick.outputs.plan_id }}"
          ENV_ID="\${{ steps.pick.outputs.env_id }}"
          PAYLOAD=$(jq -n \\
            --arg trigger "cicd" \\
            --arg plan "$PLAN_ID" \\
            --arg env  "$ENV_ID" \\
            '{trigger:$trigger, override_url:null}
              + (if $plan != "" then {plan_id:$plan} else {} end)
              + (if $env  != "" then {env_id:$env}  else {} end)')
          EXEC=$(curl -sS -X POST "${apiBase}/projects/${pid}/execute" \\
            -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
            -H "Content-Type: application/json" -d "$PAYLOAD" | jq -r '.id')
          echo "execution_id=$EXEC" >> "$GITHUB_OUTPUT"

      - name: Wait for result
        id: wait
        run: |
          EXEC="\${{ steps.trigger.outputs.execution_id }}"
          for i in $(seq 1 360); do
            S=$(curl -sS "${apiBase}/executions/$EXEC" \\
              -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" | jq -r '.status')
            case "$S" in passed|failed|stopped) break ;; esac
            sleep 5
          done
          echo "status=$S" >> "$GITHUB_OUTPUT"

      - name: Download XLSX report
        if: always() && steps.trigger.outputs.execution_id != ''
        run: |
          EXEC="\${{ steps.trigger.outputs.execution_id }}"
          curl -sSL "${apiBase}/executions/$EXEC/export?fmt=xlsx" \\
            -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
            -o "qa-report-$EXEC.xlsx" || true

      - name: Upload report artifact
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: qa-report
          path: qa-report-*.xlsx
          if-no-files-found: ignore

      - name: Fail pipeline if not passed
        run: |
          [ "\${{ steps.wait.outputs.status }}" = "passed" ] || exit 1
`;
}

// --- GitLab CI ----------------------------------------------------------
// GitLab uses matching on $CI_COMMIT_REF_NAME. We generate ONE job with an
// inline bash case statement (identical logic to the GitHub version).
export function buildGitlabCi({ project, apiBase }) {
  const pid = project?.id || "<project_id>";
  const name = project?.name || "project";
  const rules = Array.isArray(project?.branch_rules) ? project.branch_rules : [];
  const caseStmts = rules.length
    ? rules
        .map((r) => {
          const pat = (r.pattern || "*").replace(/'/g, "");
          const plan = r.plan_id ? `PLAN_ID='${r.plan_id}'` : `PLAN_ID=''`;
          const env = r.env_id ? `ENV_ID='${r.env_id}'` : `ENV_ID=''`;
          return `      ${pat}) ${plan}; ${env} ;;`;
        })
        .join("\n")
    : `      # no branch rules configured — uses active plan`;

  return `# Greenlight — GitLab CI for ${name}
# Project: ${pid}
stages:
  - qa

qassist:
  stage: qa
  image: alpine:3.20
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
    - if: '$CI_PIPELINE_SOURCE == "web"'
  before_script:
    - apk add --no-cache curl jq bash
  script: |
    BRANCH="\${CI_MERGE_REQUEST_SOURCE_BRANCH_NAME:-$CI_COMMIT_REF_NAME}"
    PLAN_ID=''
    ENV_ID=''
    case "$BRANCH" in
${caseStmts}
    esac
    echo "Branch: $BRANCH · Plan: $PLAN_ID · Env: $ENV_ID"
    PAYLOAD=$(jq -n --arg t cicd --arg p "$PLAN_ID" --arg e "$ENV_ID" \\
      '{trigger:$t, override_url:null}
        + (if $p != "" then {plan_id:$p} else {} end)
        + (if $e != "" then {env_id:$e}  else {} end)')
    EXEC=$(curl -sS -X POST "${apiBase}/projects/${pid}/execute" \\
      -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
      -H "Content-Type: application/json" -d "$PAYLOAD" | jq -r '.id')
    echo "Execution: $EXEC"
    for i in $(seq 1 360); do
      S=$(curl -sS "${apiBase}/executions/$EXEC" \\
        -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" | jq -r '.status')
      echo "[$i] status=$S"
      case "$S" in passed|failed|stopped) break ;; esac
      sleep 5
    done
    curl -sSL "${apiBase}/executions/$EXEC/export?fmt=xlsx" \\
      -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
      -o "qa-report-$EXEC.xlsx" || true
    [ "$S" = "passed" ]
  artifacts:
    when: always
    paths:
      - qa-report-*.xlsx
    expire_in: 30 days
`;
}

// --- CircleCI -----------------------------------------------------------
export function buildCircleCi({ project, apiBase }) {
  const pid = project?.id || "<project_id>";
  const name = project?.name || "project";
  const rules = Array.isArray(project?.branch_rules) ? project.branch_rules : [];
  const caseStmts = rules.length
    ? rules
        .map((r) => {
          const pat = (r.pattern || "*").replace(/'/g, "");
          const plan = r.plan_id ? `PLAN_ID='${r.plan_id}'` : `PLAN_ID=''`;
          const env = r.env_id ? `ENV_ID='${r.env_id}'` : `ENV_ID=''`;
          return `                ${pat}) ${plan}; ${env} ;;`;
        })
        .join("\n")
    : `                # no branch rules configured — uses active plan`;

  return `# Greenlight — CircleCI for ${name}
# Project: ${pid}
version: 2.1

jobs:
  qassist:
    docker:
      - image: cimg/base:2024.05
    steps:
      - run:
          name: Install curl + jq
          command: sudo apt-get update && sudo apt-get install -y jq curl
      - run:
          name: Run Greenlight regression
          command: |
            BRANCH="$CIRCLE_BRANCH"
            PLAN_ID=''
            ENV_ID=''
            case "$BRANCH" in
${caseStmts}
            esac
            PAYLOAD=$(jq -n --arg t cicd --arg p "$PLAN_ID" --arg e "$ENV_ID" \\
              '{trigger:$t, override_url:null}
                + (if $p != "" then {plan_id:$p} else {} end)
                + (if $e != "" then {env_id:$e}  else {} end)')
            EXEC=$(curl -sS -X POST "${apiBase}/projects/${pid}/execute" \\
              -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
              -H "Content-Type: application/json" -d "$PAYLOAD" | jq -r '.id')
            echo "Execution: $EXEC"
            for i in $(seq 1 360); do
              S=$(curl -sS "${apiBase}/executions/$EXEC" \\
                -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" | jq -r '.status')
              case "$S" in passed|failed|stopped) break ;; esac
              sleep 5
            done
            mkdir -p artifacts
            curl -sSL "${apiBase}/executions/$EXEC/export?fmt=xlsx" \\
              -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
              -o "artifacts/qa-report-$EXEC.xlsx" || true
            [ "$S" = "passed" ]
      - store_artifacts:
          path: artifacts

workflows:
  qa:
    jobs:
      - qassist
`;
}

// --- Azure DevOps Pipelines --------------------------------------------
export function buildAzurePipeline({ project, apiBase }) {
  const pid = project?.id || "<project_id>";
  const name = project?.name || "project";
  const rules = Array.isArray(project?.branch_rules) ? project.branch_rules : [];
  const caseStmts = rules.length
    ? rules
        .map((r) => {
          const pat = (r.pattern || "*").replace(/'/g, "");
          const plan = r.plan_id ? `PLAN_ID='${r.plan_id}'` : `PLAN_ID=''`;
          const env = r.env_id ? `ENV_ID='${r.env_id}'` : `ENV_ID=''`;
          return `          ${pat}) ${plan}; ${env} ;;`;
        })
        .join("\n")
    : `          # no branch rules configured — uses active plan`;

  return `# Greenlight — Azure DevOps Pipeline for ${name}
# Project: ${pid}
trigger: none

pr:
  branches:
    include:
      - '*'

pool:
  vmImage: 'ubuntu-latest'

steps:
  - bash: sudo apt-get update && sudo apt-get install -y jq
    displayName: 'Install jq'

  - bash: |
      BRANCH="$(System.PullRequest.SourceBranch)"
      BRANCH="\${BRANCH#refs/heads/}"
      [ -z "$BRANCH" ] && BRANCH="$(Build.SourceBranchName)"
      PLAN_ID=''
      ENV_ID=''
      case "$BRANCH" in
${caseStmts}
      esac
      PAYLOAD=$(jq -n --arg t cicd --arg p "$PLAN_ID" --arg e "$ENV_ID" \\
        '{trigger:$t, override_url:null}
          + (if $p != "" then {plan_id:$p} else {} end)
          + (if $e != "" then {env_id:$e}  else {} end)')
      EXEC=$(curl -sS -X POST "${apiBase}/projects/${pid}/execute" \\
        -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
        -H "Content-Type: application/json" -d "$PAYLOAD" | jq -r '.id')
      echo "##vso[task.setvariable variable=QASSIST_EXEC]$EXEC"
      for i in $(seq 1 360); do
        S=$(curl -sS "${apiBase}/executions/$EXEC" \\
          -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" | jq -r '.status')
        case "$S" in passed|failed|stopped) break ;; esac
        sleep 5
      done
      echo "##vso[task.setvariable variable=QASSIST_STATUS]$S"
    displayName: 'Trigger Greenlight & wait'

  - bash: |
      mkdir -p "$(Build.ArtifactStagingDirectory)"
      curl -sSL "${apiBase}/executions/$(QASSIST_EXEC)/export?fmt=xlsx" \\
        -H "Authorization: Bearer $GREENLIGHT_API_TOKEN" \\
        -o "$(Build.ArtifactStagingDirectory)/qa-report-$(QASSIST_EXEC).xlsx" || true
    displayName: 'Download report'
    condition: always()

  - task: PublishPipelineArtifact@1
    condition: always()
    inputs:
      targetPath: $(Build.ArtifactStagingDirectory)
      artifact: qa-report

  - bash: |
      [ "$(QASSIST_STATUS)" = "passed" ]
    displayName: 'Fail if not passed'
`;
}

// Metadata used by the UI — keeps the page declarative.
export const CI_TARGETS = [
  {
    id: "github",
    label: "GitHub Actions",
    filename: (p) => `.github/workflows/qassist-${nameSlug(p?.name)}.yml`,
    downloadName: (p) => `qassist-${nameSlug(p?.name)}.yml`,
    lang: "yaml",
    build: buildGithubWorkflow,
  },
  {
    id: "gitlab",
    label: "GitLab CI",
    filename: () => `.gitlab-ci.yml`,
    downloadName: (p) => `qassist-${nameSlug(p?.name)}-gitlab-ci.yml`,
    lang: "yaml",
    build: buildGitlabCi,
  },
  {
    id: "circleci",
    label: "CircleCI",
    filename: () => `.circleci/config.yml`,
    downloadName: (p) => `qassist-${nameSlug(p?.name)}-circleci.yml`,
    lang: "yaml",
    build: buildCircleCi,
  },
  {
    id: "azure",
    label: "Azure DevOps",
    filename: () => `azure-pipelines.yml`,
    downloadName: (p) => `qassist-${nameSlug(p?.name)}-azure.yml`,
    lang: "yaml",
    build: buildAzurePipeline,
  },
];
