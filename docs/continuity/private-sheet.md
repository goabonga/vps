# Private sheet and envelope

**This page is an empty template. The repository is public: never commit it once it is filled in.** Keep it encrypted, in a
place that opens without the server, without GitHub and without your computer. Print one copy for the envelope.

## The sheet

```text
Updated on:

THE SERVER
  Name at OVHcloud and address (IPv4, IPv6):
  Offer, region, date of the next payment:
  Fingerprint of its SSH key (ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub):

THE ACCOUNTS                       login    where the recovery codes are    end of the payment card
  OVHcloud (customer number):
  GitHub:
  Domain name (registrar, end date):
  DNS (provider, records to write again):
  Mailbox that receives the messages of all of them:
  Password manager:

THE COPIES OF THE KEYS             place 1          place 2          opened and checked on
  SSH key ovh_vps:
  Root of step-ca, and its password (apart):
  seal.key and recovery.key of OpenBao:
  postgresql.key, which reads the copies of the database:
  storage.json, the access that reads their buckets:
  infra/.env:
  GPG key, and its passphrase (apart):
  Copy of the VPN:
  How to open the encrypted copies: gpg --decrypt <file> | tar -x      (the passphrase apart)

DATES
  End of GH_PAT:
  End of the intermediate of step-ca: December 2028, unless it was made again
  End of the GPG key: 12 July 2030, unless it was changed

WHO TO CALL
  Support of OVHcloud (number, code to give):
  Support of GitHub (address):
  Somebody who can help with Linux and Kubernetes:
  Persons concerned by the data, and who must be told in case of a leak:

WHERE THE USERS ARE WARNED:
```

## The envelope

For the person who opens it when the owner cannot act. That person may know nothing of servers.

Put in it:

- the sheet above, printed, and **how to open the password manager** or the encrypted copies;
- the recovery codes of the second factors: without them a password is not enough;
- one page in plain words, such as:

```text
This service is: ........................ It is used by: ........................
If nothing is done, it goes on until the next payment, on: ............
To keep it: pay the invoices of OVHcloud and of the domain name. Touch nothing else.
To close it: warn the users at ............, wait .... days, then stop the offer in the
  control panel of OVHcloud. This deletes the data: ........ must receive a copy first.
To have it repaired: give the sheet to ........................, and the address
  https://github.com/goabonga/vps, directory docs/runbooks.
Do not give these codes by phone or by message to anybody, support included.
```

Close it, sign over the seal, write the date. Replace it after each change of a key, and check it each year. Do not put
together in the same place the encrypted copies and what opens them.

**To decide by the owner**: who receives it. There is nobody today.
