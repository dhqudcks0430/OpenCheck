"""Closed vulnerability classes of source-review profile v7. Generated: take no hand edit.

Spec: "v7 closed vulnerability classes" of the static-repository-analysis product design. Written by
``scripts/generate_source_review_v7_classes.py`` from MITRE CWE View-1003 of CWE version 5.0, catalog date 2026-10-28, cwec_v5.0.xml, taken whole. This table is the
normative artifact, and the XML is not committed. ``cwe_ids`` of a class is the member and the ids that roll up to it.
"""
from __future__ import annotations

from opencheck.contracts.serialization import canonical_json_bytes, sha256_bytes

SOURCE_REVIEW_V7_CATALOG_SHA256 = "47165a9593def89c69b9ef50c34d99ac68db55df8373613e85e9cc9ceecefb1d"

SOURCE_REVIEW_V7_CLASS_IDS: tuple[str, ...] = (
    "CWE-20", "CWE-22", "CWE-59", "CWE-74", "CWE-77", "CWE-78", "CWE-79", "CWE-88", "CWE-89", "CWE-91", "CWE-94",
    "CWE-116", "CWE-119", "CWE-120", "CWE-125", "CWE-129", "CWE-131", "CWE-134", "CWE-178", "CWE-190", "CWE-191",
    "CWE-193", "CWE-200", "CWE-203", "CWE-209", "CWE-212", "CWE-252", "CWE-269", "CWE-273", "CWE-276", "CWE-281",
    "CWE-287", "CWE-290", "CWE-294", "CWE-295", "CWE-306", "CWE-307", "CWE-311", "CWE-312", "CWE-319", "CWE-326",
    "CWE-327", "CWE-330", "CWE-331", "CWE-335", "CWE-338", "CWE-345", "CWE-346", "CWE-347", "CWE-352", "CWE-354",
    "CWE-362", "CWE-367", "CWE-369", "CWE-384", "CWE-400", "CWE-401", "CWE-404", "CWE-407", "CWE-415", "CWE-416",
    "CWE-425", "CWE-426", "CWE-427", "CWE-428", "CWE-434", "CWE-436", "CWE-444", "CWE-459", "CWE-470", "CWE-476",
    "CWE-494", "CWE-502", "CWE-521", "CWE-522", "CWE-532", "CWE-552", "CWE-565", "CWE-601", "CWE-610", "CWE-611",
    "CWE-613", "CWE-617", "CWE-639", "CWE-640", "CWE-662", "CWE-665", "CWE-667", "CWE-668", "CWE-669", "CWE-670",
    "CWE-672", "CWE-674", "CWE-681", "CWE-682", "CWE-697", "CWE-704", "CWE-706", "CWE-732", "CWE-754", "CWE-755",
    "CWE-763", "CWE-770", "CWE-772", "CWE-776", "CWE-787", "CWE-798", "CWE-824", "CWE-829", "CWE-834", "CWE-835",
    "CWE-838", "CWE-843", "CWE-862", "CWE-863", "CWE-908", "CWE-909", "CWE-913", "CWE-916", "CWE-917", "CWE-918",
    "CWE-920", "CWE-922", "CWE-924", "CWE-1021", "CWE-1188", "CWE-1236", "CWE-1284", "CWE-1321", "CWE-1333",
    "OTHER-WEAKNESS",
)

SOURCE_REVIEW_V7_CLASSES: tuple[dict, ...] = (
    {"class_id": "CWE-20", "name": 'Improper Input Validation', "view_parent": None, "cwe_ids": [
        20, 102, 105, 106, 108, 109, 112, 179, 180, 181, 554, 622, 781, 1173, 1174, 1285, 1286, 1287, 1288, 1289,
    ]},
    {"class_id": "CWE-22", "name": 'Improper Limitation of a Pathname to a Restricted Directory', "view_parent": "CWE-706", "cwe_ids": [
        22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40,
    ]},
    {"class_id": "CWE-59", "name": 'Improper Link Resolution Before File Access', "view_parent": "CWE-706", "cwe_ids": [
        59, 61, 62, 64, 65, 1386,
    ]},
    {"class_id": "CWE-74", "name": 'Improper Neutralization of Special Elements in Output Used by a Downstream Component', "view_parent": None, "cwe_ids": [
        74, 75, 76, 90, 93, 99, 462, 641, 694, 943,
    ]},
    {"class_id": "CWE-77", "name": 'Improper Neutralization of Special Elements used in a Command', "view_parent": "CWE-74", "cwe_ids": [
        77, 624, 1427,
    ]},
    {"class_id": "CWE-78", "name": 'Improper Neutralization of Special Elements used in an OS Command', "view_parent": "CWE-74", "cwe_ids": [
        78,
    ]},
    {"class_id": "CWE-79", "name": 'Improper Neutralization of Input During Web Page Generation', "view_parent": "CWE-74", "cwe_ids": [
        79, 80, 81, 82, 83, 84, 85, 86, 87,
    ]},
    {"class_id": "CWE-88", "name": 'Improper Neutralization of Argument Delimiters in a Command', "view_parent": "CWE-74", "cwe_ids": [
        88,
    ]},
    {"class_id": "CWE-89", "name": 'Improper Neutralization of Special Elements used in an SQL Command', "view_parent": "CWE-74", "cwe_ids": [
        89, 564,
    ]},
    {"class_id": "CWE-91", "name": 'XML Injection', "view_parent": "CWE-74", "cwe_ids": [
        91, 643, 652,
    ]},
    {"class_id": "CWE-94", "name": 'Improper Control of Generation of Code', "view_parent": "CWE-74", "cwe_ids": [
        94, 95, 96, 97, 1336,
    ]},
    {"class_id": "CWE-116", "name": 'Improper Encoding or Escaping of Output', "view_parent": None, "cwe_ids": [
        116, 117, 644,
    ]},
    {"class_id": "CWE-119", "name": 'Improper Restriction of Operations within the Bounds of a Memory Buffer', "view_parent": None, "cwe_ids": [
        119, 466, 786, 788, 805, 806, 822, 823, 825,
    ]},
    {"class_id": "CWE-120", "name": 'Buffer Copy without Checking Size of Input', "view_parent": "CWE-119", "cwe_ids": [
        120,
    ]},
    {"class_id": "CWE-125", "name": 'Out-of-bounds Read', "view_parent": "CWE-119", "cwe_ids": [
        125, 126, 127,
    ]},
    {"class_id": "CWE-129", "name": 'Improper Validation of Array Index', "view_parent": "CWE-20", "cwe_ids": [
        129,
    ]},
    {"class_id": "CWE-131", "name": 'Incorrect Calculation of Buffer Size', "view_parent": "CWE-682", "cwe_ids": [
        131, 467,
    ]},
    {"class_id": "CWE-134", "name": 'Use of Externally-Controlled Format String', "view_parent": "CWE-668", "cwe_ids": [
        134,
    ]},
    {"class_id": "CWE-178", "name": 'Improper Handling of Case Sensitivity', "view_parent": "CWE-706", "cwe_ids": [
        178,
    ]},
    {"class_id": "CWE-190", "name": 'Integer Overflow or Wraparound', "view_parent": "CWE-682", "cwe_ids": [
        190, 680,
    ]},
    {"class_id": "CWE-191", "name": 'Integer Underflow (Wrap or Wraparound)', "view_parent": "CWE-682", "cwe_ids": [
        191,
    ]},
    {"class_id": "CWE-193", "name": 'Off-by-one Error', "view_parent": "CWE-682", "cwe_ids": [
        193,
    ]},
    {"class_id": "CWE-200", "name": 'Exposure of Sensitive Information to an Unauthorized Actor', "view_parent": None, "cwe_ids": [
        200, 201, 213, 214, 215, 359, 497, 531, 538, 540, 541, 548, 598, 615, 651, 1273, 1295, 1431,
    ]},
    {"class_id": "CWE-203", "name": 'Observable Discrepancy', "view_parent": "CWE-200", "cwe_ids": [
        203, 204, 205, 206, 207, 208, 1255, 1300, 1303,
    ]},
    {"class_id": "CWE-209", "name": 'Generation of Error Message Containing Sensitive Information', "view_parent": "CWE-200", "cwe_ids": [
        209, 210, 211, 535, 536, 537, 550,
    ]},
    {"class_id": "CWE-212", "name": 'Improper Removal of Sensitive Information Before Storage or Transfer', "view_parent": "CWE-669", "cwe_ids": [
        212, 1266,
    ]},
    {"class_id": "CWE-252", "name": 'Unchecked Return Value', "view_parent": "CWE-754", "cwe_ids": [
        252, 690,
    ]},
    {"class_id": "CWE-269", "name": 'Improper Privilege Management', "view_parent": None, "cwe_ids": [
        9, 250, 266, 267, 268, 269, 270, 271, 272, 520, 556, 623, 648, 1022, 1268,
    ]},
    {"class_id": "CWE-273", "name": 'Improper Check for Dropped Privileges', "view_parent": "CWE-754", "cwe_ids": [
        273,
    ]},
    {"class_id": "CWE-276", "name": 'Incorrect Default Permissions', "view_parent": "CWE-732", "cwe_ids": [
        276,
    ]},
    {"class_id": "CWE-281", "name": 'Improper Preservation of Permissions', "view_parent": "CWE-732", "cwe_ids": [
        281,
    ]},
    {"class_id": "CWE-287", "name": 'Improper Authentication', "view_parent": None, "cwe_ids": [
        262, 263, 287, 289, 301, 302, 303, 304, 305, 308, 309, 593, 603, 620, 645, 836, 1390, 1391, 1392, 1393, 1394,
    ]},
    {"class_id": "CWE-290", "name": 'Authentication Bypass by Spoofing', "view_parent": "CWE-287", "cwe_ids": [
        290, 291, 293, 350,
    ]},
    {"class_id": "CWE-294", "name": 'Authentication Bypass by Capture-replay', "view_parent": "CWE-287", "cwe_ids": [
        294,
    ]},
    {"class_id": "CWE-295", "name": 'Improper Certificate Validation', "view_parent": "CWE-287", "cwe_ids": [
        295, 296, 297, 298, 299, 370, 599,
    ]},
    {"class_id": "CWE-306", "name": 'Missing Authentication for Critical Functionality', "view_parent": "CWE-287", "cwe_ids": [
        288, 306, 322, 1299,
    ]},
    {"class_id": "CWE-307", "name": 'Improper Restriction of Excessive Authentication Attempts', "view_parent": "CWE-287", "cwe_ids": [
        307,
    ]},
    {"class_id": "CWE-311", "name": 'Missing Encryption of Sensitive Data', "view_parent": None, "cwe_ids": [
        311,
    ]},
    {"class_id": "CWE-312", "name": 'Cleartext Storage of Sensitive Information', "view_parent": "CWE-311", "cwe_ids": [
        312, 313, 314, 315, 316, 317, 318, 526,
    ]},
    {"class_id": "CWE-319", "name": 'Cleartext Transmission of Sensitive Information', "view_parent": "CWE-311", "cwe_ids": [
        5, 319, 614, 1428,
    ]},
    {"class_id": "CWE-326", "name": 'Inadequate Encryption Strength', "view_parent": None, "cwe_ids": [
        326,
    ]},
    {"class_id": "CWE-327", "name": 'Use of a Broken or Risky Cryptographic Algorithm', "view_parent": None, "cwe_ids": [
        325, 327, 328, 780, 1240,
    ]},
    {"class_id": "CWE-330", "name": 'Use of Insufficiently Random Values', "view_parent": None, "cwe_ids": [
        6, 323, 329, 330, 334, 340, 341, 342, 343, 344, 587, 1204, 1241,
    ]},
    {"class_id": "CWE-331", "name": 'Insufficient Entropy', "view_parent": "CWE-330", "cwe_ids": [
        331, 332, 333,
    ]},
    {"class_id": "CWE-335", "name": 'Incorrect Usage of Seeds in Pseudo-Random Number Generator (PRNG)', "view_parent": "CWE-330", "cwe_ids": [
        335, 336, 337, 339,
    ]},
    {"class_id": "CWE-338", "name": 'Use of Cryptographically Weak Pseudo-Random Number Generator (PRNG)', "view_parent": "CWE-330", "cwe_ids": [
        338,
    ]},
    {"class_id": "CWE-345", "name": 'Insufficient Verification of Data Authenticity', "view_parent": None, "cwe_ids": [
        345, 348, 349, 351, 353, 360, 422, 616, 646, 649, 1293,
    ]},
    {"class_id": "CWE-346", "name": 'Origin Validation Error', "view_parent": "CWE-345", "cwe_ids": [
        346, 925, 940, 1385,
    ]},
    {"class_id": "CWE-347", "name": 'Improper Verification of Cryptographic Signature', "view_parent": "CWE-345", "cwe_ids": [
        347,
    ]},
    {"class_id": "CWE-352", "name": 'Cross-Site Request Forgery', "view_parent": "CWE-345", "cwe_ids": [
        352,
    ]},
    {"class_id": "CWE-354", "name": 'Improper Validation of Integrity Check Value', "view_parent": "CWE-345", "cwe_ids": [
        354,
    ]},
    {"class_id": "CWE-362", "name": 'Concurrent Execution using Shared Resource with Improper Synchronization', "view_parent": None, "cwe_ids": [
        362, 364, 366, 368, 421, 432, 689, 828, 831, 1223, 1298,
    ]},
    {"class_id": "CWE-367", "name": 'Time-of-check Time-of-use (TOCTOU) Race Condition', "view_parent": "CWE-362", "cwe_ids": [
        363, 367,
    ]},
    {"class_id": "CWE-369", "name": 'Divide By Zero', "view_parent": "CWE-682", "cwe_ids": [
        369,
    ]},
    {"class_id": "CWE-384", "name": 'Session Fixation', "view_parent": "CWE-610", "cwe_ids": [
        384,
    ]},
    {"class_id": "CWE-400", "name": 'Uncontrolled Resource Consumption', "view_parent": None, "cwe_ids": [
        400, 405, 406, 408, 409, 771, 773, 779, 1042, 1046, 1049, 1050, 1063, 1067, 1072, 1073, 1084, 1089, 1094, 1176,
        1235, 1246,
    ]},
    {"class_id": "CWE-401", "name": 'Missing Release of Memory after Effective Lifetime', "view_parent": "CWE-404", "cwe_ids": [
        401,
    ]},
    {"class_id": "CWE-404", "name": 'Improper Resource Shutdown or Release', "view_parent": None, "cwe_ids": [
        404,
    ]},
    {"class_id": "CWE-407", "name": 'Inefficient Algorithmic Complexity', "view_parent": None, "cwe_ids": [
        407,
    ]},
    {"class_id": "CWE-415", "name": 'Double Free', "view_parent": "CWE-672", "cwe_ids": [
        415,
    ]},
    {"class_id": "CWE-416", "name": 'Use After Free', "view_parent": "CWE-672", "cwe_ids": [
        416,
    ]},
    {"class_id": "CWE-425", "name": 'Direct Request', "view_parent": "CWE-862", "cwe_ids": [
        425,
    ]},
    {"class_id": "CWE-426", "name": 'Untrusted Search Path', "view_parent": "CWE-668", "cwe_ids": [
        426,
    ]},
    {"class_id": "CWE-427", "name": 'Uncontrolled Search Path Element', "view_parent": "CWE-668", "cwe_ids": [
        427,
    ]},
    {"class_id": "CWE-428", "name": 'Unquoted Search Path or Element', "view_parent": "CWE-668", "cwe_ids": [
        428,
    ]},
    {"class_id": "CWE-434", "name": 'Unrestricted Upload of File with Dangerous Type', "view_parent": "CWE-669", "cwe_ids": [
        434,
    ]},
    {"class_id": "CWE-436", "name": 'Interpretation Conflict', "view_parent": None, "cwe_ids": [
        113, 115, 436, 437, 626, 650, 1471,
    ]},
    {"class_id": "CWE-444", "name": 'Inconsistent Interpretation of HTTP Requests', "view_parent": "CWE-436", "cwe_ids": [
        444,
    ]},
    {"class_id": "CWE-459", "name": 'Incomplete Cleanup', "view_parent": "CWE-404", "cwe_ids": [
        226, 244, 459, 460, 568, 1239, 1258, 1272, 1301, 1330, 1342,
    ]},
    {"class_id": "CWE-470", "name": 'Use of Externally-Controlled Input to Select Classes or Code', "view_parent": "CWE-913", "cwe_ids": [
        470,
    ]},
    {"class_id": "CWE-476", "name": 'NULL Pointer Dereference', "view_parent": "CWE-754", "cwe_ids": [
        476,
    ]},
    {"class_id": "CWE-494", "name": 'Download of Code Without Integrity Check', "view_parent": "CWE-669", "cwe_ids": [
        494,
    ]},
    {"class_id": "CWE-502", "name": 'Deserialization of Untrusted Data', "view_parent": "CWE-913", "cwe_ids": [
        502,
    ]},
    {"class_id": "CWE-521", "name": 'Weak Password Requirements', "view_parent": "CWE-287", "cwe_ids": [
        258, 521,
    ]},
    {"class_id": "CWE-522", "name": 'Insufficiently Protected Credentials', "view_parent": "CWE-287", "cwe_ids": [
        13, 256, 257, 260, 261, 522, 523, 549, 555,
    ]},
    {"class_id": "CWE-532", "name": 'Insertion of Sensitive Information into Log File', "view_parent": "CWE-200", "cwe_ids": [
        532,
    ]},
    {"class_id": "CWE-552", "name": 'Files or Directories Accessible to External Parties', "view_parent": "CWE-668", "cwe_ids": [
        219, 220, 433, 527, 528, 529, 530, 539, 552, 553,
    ]},
    {"class_id": "CWE-565", "name": 'Reliance on Cookies without Validation and Integrity Checking', "view_parent": "CWE-669", "cwe_ids": [
        565, 784,
    ]},
    {"class_id": "CWE-601", "name": 'URL Redirection to Untrusted Site', "view_parent": "CWE-610", "cwe_ids": [
        601,
    ]},
    {"class_id": "CWE-610", "name": 'Externally Controlled Reference to a Resource in Another Sphere', "view_parent": None, "cwe_ids": [
        15, 73, 114, 441, 610,
    ]},
    {"class_id": "CWE-611", "name": 'Improper Restriction of XML External Entity Reference', "view_parent": "CWE-610", "cwe_ids": [
        611,
    ]},
    {"class_id": "CWE-613", "name": 'DEPRECATED: Insufficient Session Expiration', "view_parent": "CWE-672", "cwe_ids": [
        613,
    ]},
    {"class_id": "CWE-617", "name": 'Reachable Assertion', "view_parent": "CWE-670", "cwe_ids": [
        617,
    ]},
    {"class_id": "CWE-639", "name": 'Authorization Bypass Through User-Controlled Key', "view_parent": "CWE-863", "cwe_ids": [
        566, 639,
    ]},
    {"class_id": "CWE-640", "name": 'Weak Password Recovery Mechanism for Forgotten Password', "view_parent": "CWE-287", "cwe_ids": [
        640,
    ]},
    {"class_id": "CWE-662", "name": 'Improper Synchronization', "view_parent": None, "cwe_ids": [
        479, 543, 558, 567, 572, 574, 662, 663, 820, 821, 1058, 1088, 1096, 1264, 1265,
    ]},
    {"class_id": "CWE-665", "name": 'Improper Initialization', "view_parent": None, "cwe_ids": [
        454, 455, 665, 1051, 1052, 1221, 1279, 1419, 1434,
    ]},
    {"class_id": "CWE-667", "name": 'Improper Locking', "view_parent": "CWE-662", "cwe_ids": [
        412, 413, 414, 591, 609, 667, 764, 765, 832, 833, 1232, 1233, 1234,
    ]},
    {"class_id": "CWE-668", "name": 'Exposure of Resource to Wrong Sphere', "view_parent": None, "cwe_ids": [
        8, 374, 375, 402, 403, 472, 488, 491, 492, 495, 496, 498, 499, 524, 525, 619, 642, 668, 767, 1189, 1282, 1331,
    ]},
    {"class_id": "CWE-669", "name": 'Incorrect Resource Transfer Between Spheres', "view_parent": None, "cwe_ids": [
        243, 669, 1420, 1421, 1422, 1423,
    ]},
    {"class_id": "CWE-670", "name": 'Always-Incorrect Control Flow Implementation', "view_parent": None, "cwe_ids": [
        480, 481, 482, 483, 484, 597, 670, 698, 783,
    ]},
    {"class_id": "CWE-672", "name": 'Operation on a Resource after Expiration or Release', "view_parent": None, "cwe_ids": [
        324, 672, 910,
    ]},
    {"class_id": "CWE-674", "name": 'Uncontrolled Recursion', "view_parent": None, "cwe_ids": [
        674,
    ]},
    {"class_id": "CWE-681", "name": 'Incorrect Conversion between Numeric Types', "view_parent": "CWE-704", "cwe_ids": [
        192, 194, 195, 196, 197, 681,
    ]},
    {"class_id": "CWE-682", "name": 'Incorrect Calculation', "view_parent": None, "cwe_ids": [
        128, 135, 468, 469, 682, 1335, 1339,
    ]},
    {"class_id": "CWE-697", "name": 'Incorrect Comparison', "view_parent": None, "cwe_ids": [
        183, 184, 185, 186, 187, 478, 486, 581, 595, 625, 692, 697, 777, 1023, 1024, 1025, 1039, 1077, 1254,
    ]},
    {"class_id": "CWE-704", "name": 'Incorrect Type Conversion or Cast', "view_parent": None, "cwe_ids": [
        588, 704, 1389,
    ]},
    {"class_id": "CWE-706", "name": 'Use of Incorrectly-Resolved Name or Reference', "view_parent": None, "cwe_ids": [
        41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 66, 67, 69, 72, 386, 706, 827,
    ]},
    {"class_id": "CWE-732", "name": 'Incorrect Permission Assignment for Critical Resource', "view_parent": None, "cwe_ids": [
        277, 278, 279, 493, 500, 582, 583, 608, 732, 766, 1004,
    ]},
    {"class_id": "CWE-754", "name": 'Improper Check for Unusual or Exceptional Conditions', "view_parent": None, "cwe_ids": [
        253, 394, 754,
    ]},
    {"class_id": "CWE-755", "name": 'Improper Handling of Exceptional Conditions', "view_parent": None, "cwe_ids": [
        7, 12, 248, 274, 280, 390, 392, 395, 396, 544, 600, 636, 755, 756,
    ]},
    {"class_id": "CWE-763", "name": 'Release of Invalid Pointer or Reference', "view_parent": "CWE-404", "cwe_ids": [
        590, 761, 762, 763,
    ]},
    {"class_id": "CWE-770", "name": 'Allocation of Resources Without Limits or Throttling', "view_parent": "CWE-400", "cwe_ids": [
        770, 774, 789, 1325,
    ]},
    {"class_id": "CWE-772", "name": 'Missing Release of Resource after Effective Lifetime', "view_parent": "CWE-404", "cwe_ids": [
        772, 775, 1091,
    ]},
    {"class_id": "CWE-776", "name": 'Improper Restriction of Recursive Entity References in DTDs', "view_parent": "CWE-674", "cwe_ids": [
        776,
    ]},
    {"class_id": "CWE-787", "name": 'Out-of-bounds Write', "view_parent": "CWE-119", "cwe_ids": [
        121, 122, 123, 124, 785, 787,
    ]},
    {"class_id": "CWE-798", "name": 'Use of Hard-coded Credentials', "view_parent": "CWE-287", "cwe_ids": [
        259, 321, 798,
    ]},
    {"class_id": "CWE-824", "name": 'Access of Uninitialized Pointer', "view_parent": "CWE-119", "cwe_ids": [
        824,
    ]},
    {"class_id": "CWE-829", "name": 'Inclusion of Functionality from Untrusted Control Sphere', "view_parent": "CWE-669", "cwe_ids": [
        98, 829, 830,
    ]},
    {"class_id": "CWE-834", "name": 'Excessive Iteration', "view_parent": None, "cwe_ids": [
        834, 1322,
    ]},
    {"class_id": "CWE-835", "name": 'Loop with Unreachable Exit Condition', "view_parent": "CWE-834", "cwe_ids": [
        835,
    ]},
    {"class_id": "CWE-838", "name": 'Inappropriate Encoding for Output Context', "view_parent": "CWE-116", "cwe_ids": [
        838,
    ]},
    {"class_id": "CWE-843", "name": 'Access of Resource Using Incompatible Type', "view_parent": "CWE-704", "cwe_ids": [
        843,
    ]},
    {"class_id": "CWE-862", "name": 'Missing Authorization', "view_parent": None, "cwe_ids": [
        424, 638, 862, 939, 1314,
    ]},
    {"class_id": "CWE-863", "name": 'Incorrect Authorization', "view_parent": None, "cwe_ids": [
        551, 647, 804, 863, 942, 1244,
    ]},
    {"class_id": "CWE-908", "name": 'Use of Uninitialized Resource', "view_parent": "CWE-665", "cwe_ids": [
        457, 908,
    ]},
    {"class_id": "CWE-909", "name": 'Missing Initialization of Resource', "view_parent": "CWE-665", "cwe_ids": [
        456, 909, 1271,
    ]},
    {"class_id": "CWE-913", "name": 'Improper Control of Dynamically-Managed Code Resources', "view_parent": None, "cwe_ids": [
        621, 627, 913, 914, 915,
    ]},
    {"class_id": "CWE-916", "name": 'Use of Password Hash With Insufficient Computational Effort', "view_parent": "CWE-327", "cwe_ids": [
        759, 760, 916,
    ]},
    {"class_id": "CWE-917", "name": 'Improper Neutralization of Special Elements used in an Expression Language Statement', "view_parent": "CWE-74", "cwe_ids": [
        917,
    ]},
    {"class_id": "CWE-918", "name": 'Server-Side Request Forgery', "view_parent": "CWE-610", "cwe_ids": [
        918,
    ]},
    {"class_id": "CWE-920", "name": 'Improper Restriction of Power Consumption', "view_parent": "CWE-400", "cwe_ids": [
        920,
    ]},
    {"class_id": "CWE-922", "name": 'Insecure Storage of Sensitive Information', "view_parent": None, "cwe_ids": [
        921, 922,
    ]},
    {"class_id": "CWE-924", "name": 'Improper Enforcement of Message Integrity During Transmission in a Communication Channel', "view_parent": "CWE-345", "cwe_ids": [
        924,
    ]},
    {"class_id": "CWE-1021", "name": 'Improper Restriction of Rendered UI Layers or Frames', "view_parent": "CWE-610", "cwe_ids": [
        1021,
    ]},
    {"class_id": "CWE-1188", "name": 'Initialization of a Resource with an Insecure Default', "view_parent": "CWE-665", "cwe_ids": [
        453, 1188,
    ]},
    {"class_id": "CWE-1236", "name": 'Improper Neutralization of Formula Elements in a CSV File', "view_parent": "CWE-74", "cwe_ids": [
        1236,
    ]},
    {"class_id": "CWE-1284", "name": 'Improper Validation of Specified Quantity in Input', "view_parent": "CWE-20", "cwe_ids": [
        606, 839, 1284,
    ]},
    {"class_id": "CWE-1321", "name": 'Improperly Controlled Modification of Object Prototype Attributes', "view_parent": "CWE-913", "cwe_ids": [
        1321,
    ]},
    {"class_id": "CWE-1333", "name": 'Inefficient Regular Expression Complexity', "view_parent": "CWE-407", "cwe_ids": [
        1333,
    ]},
    {"class_id": "OTHER-WEAKNESS", "name": 'Other weakness', "view_parent": None, "cwe_ids": [
        11, 14, 71, 92, 103, 104, 107, 110, 111, 118, 130, 132, 138, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149,
        150, 151, 152, 153, 154, 155, 156, 157, 158, 159, 160, 161, 162, 163, 164, 165, 166, 167, 168, 170, 172, 173,
        174, 175, 176, 177, 182, 188, 198, 202, 216, 217, 218, 221, 222, 223, 224, 225, 228, 229, 230, 231, 232, 233,
        234, 235, 236, 237, 238, 239, 240, 241, 242, 245, 246, 247, 249, 282, 283, 284, 285, 286, 292, 300, 356, 357,
        358, 365, 372, 373, 377, 378, 379, 382, 383, 385, 391, 393, 397, 410, 419, 420, 423, 430, 431, 435, 439, 440,
        443, 446, 447, 448, 449, 450, 451, 458, 463, 464, 471, 473, 474, 475, 477, 487, 489, 501, 506, 507, 508, 509,
        510, 511, 512, 514, 515, 516, 533, 534, 542, 545, 546, 547, 560, 561, 562, 563, 570, 571, 573, 575, 576, 577,
        578, 579, 580, 584, 585, 586, 589, 592, 594, 596, 602, 605, 607, 612, 618, 628, 637, 653, 654, 655, 656, 657,
        664, 666, 671, 673, 675, 676, 683, 684, 685, 686, 687, 688, 691, 693, 695, 696, 703, 705, 707, 708, 710, 733,
        749, 757, 758, 768, 769, 778, 782, 790, 791, 792, 793, 794, 795, 796, 797, 799, 807, 826, 837, 841, 842, 911,
        912, 923, 926, 927, 941, 1007, 1037, 1038, 1041, 1043, 1044, 1045, 1047, 1048, 1053, 1054, 1055, 1056, 1057,
        1059, 1060, 1061, 1062, 1064, 1065, 1066, 1068, 1069, 1070, 1071, 1074, 1075, 1076, 1078, 1079, 1080, 1082,
        1083, 1085, 1086, 1087, 1090, 1092, 1093, 1095, 1097, 1098, 1099, 1100, 1101, 1102, 1103, 1104, 1105, 1106,
        1107, 1108, 1109, 1110, 1111, 1112, 1113, 1114, 1115, 1116, 1117, 1118, 1119, 1120, 1121, 1122, 1123, 1124,
        1125, 1126, 1127, 1164, 1177, 1187, 1190, 1191, 1192, 1193, 1209, 1220, 1222, 1224, 1229, 1230, 1231, 1242,
        1243, 1245, 1247, 1248, 1249, 1250, 1251, 1252, 1253, 1256, 1257, 1259, 1260, 1261, 1262, 1263, 1267, 1269,
        1270, 1274, 1275, 1276, 1277, 1278, 1280, 1281, 1283, 1290, 1291, 1292, 1294, 1296, 1297, 1302, 1304, 1310,
        1311, 1312, 1313, 1315, 1316, 1317, 1318, 1319, 1320, 1323, 1324, 1326, 1327, 1328, 1329, 1332, 1334, 1338,
        1341, 1351, 1357, 1384, 1395, 1426, 1429, 1461, 1462, 1463, 1464, 1465, 1466, 1467, 1469, 1470, 1472, 1473,
        1474, 1475, 1476,
    ]},
)

SOURCE_REVIEW_V7_CLASS_TABLE_SHA256 = sha256_bytes(canonical_json_bytes(SOURCE_REVIEW_V7_CLASSES))
