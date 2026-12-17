# How GitHub Actions gets into AWS without any stored key (OIDC).
#
# Each workflow run carries a short-lived signed token from GitHub that names the repository and the
# branch or event it is running for. AWS checks the signature and the conditions below, then issues
# credentials that expire in about an hour. There is no access key, so there is nothing in the
# repository or in GitHub's settings to leak or rotate. What is public is only these rules, and they
# grant nothing to anyone outside the named repository and ref.
#
# Three roles with different power:
#   github-plan            pull requests: can read the infrastructure to run `terraform plan`.
#   github-deploy          main branch only: can push the pipeline image and the website, nothing else.
#   github-records-mirror  the records-mirror environment only: can read the locked weeks and the
#                          ledger so the mirror workflow can copy them into git. It cannot write.
# None can touch IAM or billing, write to the records bucket, or write the published data.

# This repository issues "immutable" subject claims: the owner and repository appear by numeric ID as well
# as by name, so deleting the repository and creating another with the same name would not match. The
# value is what `gh api repos/OWNER/REPO/actions/oidc/customization/sub` reports as sub_claim_prefix.
variable "github_subject_prefix" {
  type    = string
  default = "repo:John-Wasikye@171445038/nfl-player-performance@1376487382"
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "github_trust" {
  for_each = {
    plan   = "${var.github_subject_prefix}:pull_request"
    deploy = "${var.github_subject_prefix}:ref:refs/heads/main"
    # A job that names a GitHub environment gets that environment as its subject instead of the
    # branch, so this role cannot be assumed by the deploy workflow, and the deploy role cannot be
    # assumed by the mirror. The environment only accepts runs from main (set in GitHub).
    mirror = "${var.github_subject_prefix}:environment:records-mirror"
  }

  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    # An exact match, never a wildcard: any other repository, branch, tag or fork is refused.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [each.value]
    }
  }
}

# ---- pull requests: read-only ---------------------------------------------------------------------

resource "aws_iam_role" "github_plan" {
  name                 = "github-plan"
  assume_role_policy   = data.aws_iam_policy_document.github_trust["plan"].json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "github_plan_read" {
  role       = aws_iam_role.github_plan.name
  policy_arn = "arn:aws:iam::aws:policy/ReadOnlyAccess"
}

# ReadOnlyAccess can read object contents. Planning only needs bucket configuration and the state
# file, so the data buckets are closed to it explicitly (an explicit deny beats any allow).
data "aws_iam_policy_document" "github_plan_limits" {
  statement {
    sid       = "NoDataReads"
    effect    = "Deny"
    actions   = ["s3:GetObject", "s3:GetObjectVersion"]
    resources = [for arn in values(local.bucket_arns) : "${arn}/*"]
  }
}

resource "aws_iam_role_policy" "github_plan_limits" {
  name   = "no-data-reads"
  role   = aws_iam_role.github_plan.id
  policy = data.aws_iam_policy_document.github_plan_limits.json
}

# ---- main branch: ship the image and the site ------------------------------------------------------

resource "aws_iam_role" "github_deploy" {
  name                 = "github-deploy"
  assume_role_policy   = data.aws_iam_policy_document.github_trust["deploy"].json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "github_deploy" {
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "PushPipelineImage"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
    ]
    resources = [aws_ecr_repository.pipeline.arn]
  }

  statement {
    sid       = "UploadSite"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]
  }
  statement {
    sid       = "ListSite"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.site.arn]
  }
  # The daily pipeline owns data/v1/. A site deploy must never be able to overwrite or delete it.
  statement {
    sid       = "NeverTouchPublishedData"
    effect    = "Deny"
    actions   = ["s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.site.arn}/data/v1/*"]
  }

  statement {
    sid       = "RefreshCdn"
    actions   = ["cloudfront:CreateInvalidation"]
    resources = [aws_cloudfront_distribution.site.arn]
  }
}

resource "aws_iam_role_policy" "github_deploy" {
  name   = "ship-image-and-site"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy.json
}

# ---- records mirror: read the records, nothing else ------------------------------------------------

resource "aws_iam_role" "github_records_mirror" {
  name                 = "github-records-mirror"
  assume_role_policy   = data.aws_iam_policy_document.github_trust["mirror"].json
  max_session_duration = 3600
}

# Only the keys the mirror copies: the ledger and <season>/week_NN.json, which also matches
# <season>/frozen/week_NN.json because * in an S3 ARN crosses slashes. No write, delete or retention
# action is granted, so the role cannot change a record even if the workflow were rewritten.
data "aws_iam_policy_document" "github_records_mirror" {
  statement {
    sid     = "ReadRecords"
    actions = ["s3:GetObject"]
    resources = [
      "${aws_s3_bucket.records.arn}/ledger.json",
      "${aws_s3_bucket.records.arn}/*/week_*.json",
    ]
  }
  # Listing is needed to find new weeks, and makes a missing key a 404 rather than a 403.
  statement {
    sid       = "ListRecords"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.records.arn]
  }
}

resource "aws_iam_role_policy" "github_records_mirror" {
  name   = "read-records"
  role   = aws_iam_role.github_records_mirror.id
  policy = data.aws_iam_policy_document.github_records_mirror.json
}

output "github_plan_role_arn" {
  value = aws_iam_role.github_plan.arn
}

output "github_deploy_role_arn" {
  value = aws_iam_role.github_deploy.arn
}

output "github_records_mirror_role_arn" {
  value = aws_iam_role.github_records_mirror.arn
}
