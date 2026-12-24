#import "/isms/lib/document.typ": *
#show: document.with(register: yaml("/isms/register.yaml"), id: "ISMS-ISP")

= Purpose and commitment

This policy sets the security rules of the goabonga.com platform. It applies to the whole scope of
#ref-doc("ISMS-CTX"), and to every person or automation that acts in it.

By approving it, the owner commits to following these rules themselves, giving the time that they need, respecting
their legal duties and improving the ISMS. #to-validate[this commitment, by the approval]

= Principles

+ *The code is the reference.* Production changes through the repository, reviewed and traced. An intervention by hand
  is an exception, recorded, then carried over into the code.
+ *Only the owner acts on production today.* Other people may act later, through pipelines and a list of names. Rule
  set by the owner on 24 December 2026.
+ *Least privilege.* Each person, automation, service and pipeline has its own identity and nothing more than what it needs.
+ *Nothing secret in Git*, nor in a log, an issue or a public pull request.
+ *Everything is pinned and verified*: what runs is named by a digest.
+ *Closed by default*: a port, an access or a flow opens by a written decision.
+ *Copies outside the server*, whose restore is tried.
+ *A failure is seen*, through an alert that reaches somebody.
+ *What is not done is said.* A known gap goes to the register and is not passed over in silence.

= Objectives

The targets of the first two indicators were set by the owner on 24 December 2026: *10 minutes of interruption and 20
minutes of lost data at most*. They are not met today.

#let data = yaml("/isms/data/objectives.yaml")
#table(
  columns: (1.9cm, 1fr, 1.2fr),
  table.header[Objective][Statement][Indicators],
  ..data
    .objectives
    .map(goal => (
      goal.id,
      goal.title,
      data.indicators.filter(item => item.objective == goal.id).map(item => item.id + " " + item.title).join("; "),
    ))
    .flatten(),
)

The measure of each indicator is in #ref-doc("ISMS-MGT-03").

= Roles

One person holds every role. Naming them helps to know which eye to use at which moment, and to entrust one later.

#table(
  columns: (4cm, 1fr, 3.4cm),
  table.header[Role][Responsibility][Held by],
  [Management], [Sets the objectives, accepts the risks, approves, gives the means], [The owner],
  [Security officer], [Keeps the ISMS, the risk register and the register of nonconformities], [The owner],
  [Operator], [Deploys, watches, repairs, backs up], [The owner],
  [Developer], [Writes and tests], [The owner, with development tools and automation],
  [Internal auditor], [Verifies without having done the work], [#todo[chosen or not; the name goes to the private sheet]],
  [Trusted person], [Acts if the owner cannot], [#todo[designated or not; the name goes to the private sheet]],
)

== What a person alone cannot do

#table(
  columns: (3.8cm, 1fr, 1fr),
  table.header[Impossible][Consequence][Compensation],
  [Separate the duties], [Whoever writes approves. A mistake or a stolen account goes all the way.], [Mandatory tests, plan compared before the apply, signed commits, traces at GitHub. Limit: the administrator can bypass everything.],
  [Audit oneself], [The invisible defects stay.], [Automatic checks, and an audit by somebody from outside before any certification.],
  [Always be there], [Nothing is repaired while they are away.], [To be built: alerts, runbooks, sealed envelope, trusted person.],
  [Contradict oneself], [Nobody discusses an accepted risk.], [Written decisions with their reason, read again at the management review.],
)

These compensations reduce the risks. None replaces a second person, and an auditor will say so.

#gap[Automation works with the owner's account, without an identity of its own, and may have been allowed to merge and
approve. An approval in GitHub therefore does not prove that a person read the plan. The gap is open as NC-04.
#to-validate[what automation may do, with which limit]]

= Competence and awareness

The owner keeps a list of what they can do, what they are learning and what they lack, in the private sheet. They follow
at least one training or watch action per quarter.

- Date of the last version of this list: #todo[date]

= Communication

#table(
  columns: (4.4cm, 1fr, 3.6cm),
  table.header[Subject][To whom, how][When],
  [A reported flaw], [The person who reports, through the address published in #path("SECURITY.md")], [Acknowledged within 3 business days],
  [An outage], [The visitors. No channel exists outside the server], [See #ref-doc("ISMS-POL-07")],
  [A personal data breach], [The data protection authority and the people concerned, depending on the risk], [72 hours at most for the authority],
  [The documents of the ISMS], [Everybody: they are public. What is not published goes to the auditor], [At each release],
)

= Exceptions and breaches of the rules

An exception is written in #ref-doc("ISMS-MGT-04") with its reason, its duration and what compensates it. A breach of a
rule is opened there as a nonconformity. Nobody is sanctioned: the owner is alone.

= Revision

This policy is reviewed every year, and after a serious incident or an important change of the scope.
