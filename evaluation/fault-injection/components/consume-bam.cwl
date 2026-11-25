# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Consume BAM
doc: Counts the bytes of one input file declared as edam:format_2572 and writes them to a report without a format.
baseCommand: [wc, -c]
inputs:
  alignments:
    type: File
    format: edam:format_2572
    inputBinding:
      position: 1
stdout: report.txt
outputs:
  report:
    type: stdout
$namespaces:
  edam: http://edamontology.org/
$schemas:
  - http://edamontology.org/EDAM_1.18.owl
