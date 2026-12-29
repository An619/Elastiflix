terraform {
  # No hard-coded bucket or lock table: those are account- and environment-
  # specific and used to be duplicated in three places. Supply them at init time:
  #
  #   terraform init -backend-config=environments/dev.backend.hcl
  #
  # Creating the bucket/table is out of scope here on purpose - the bucket must
  # exist before init can run. Backend resources are managed separately from
  # this disposable EKS root; see docs/runbooks/eks-day.md.
  backend "s3" {}
}
