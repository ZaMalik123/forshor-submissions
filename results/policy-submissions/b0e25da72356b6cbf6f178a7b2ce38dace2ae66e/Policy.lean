import ForShor.ShorVerification.Framework.AqftDriver
import ForShor.ShorVerification.Framework.ToomCookTable
import ForShor.ShorVerification.Framework.Policy
import ForShor.ShorVerification.Submission.Decide

/-!
6-band submittedAqftDriver policy: arithmeticCT(46, 46, 45) across all 4 deltas.
-/

namespace PolicySubmission

open Shor Operations

abbrev t0K : ℕ := 7
def t0Pts : List Point := [Point.int 0, Point.frac 0, Point.int 2, Point.int (-2), Point.frac 2, Point.frac (-2), Point.int 1, Point.int (-1), Point.int 3, Point.int (-3), Point.frac 3, Point.frac 4, Point.frac (-4)]
def t0Ops : Prog t0K :=
  [ valid_ops.phaseProduct 0
  , valid_ops.phaseProduct 6
  , valid_ops.shiftL 2 2
  , valid_ops.addScaled 2 0 false 0
  , valid_ops.shiftL 4 4
  , valid_ops.addScaled 4 2 false 0
  , valid_ops.addScaled 4 6 false 6
  , valid_ops.addScaled 3 5 false 2
  , valid_ops.addScaled 5 1 true 0
  , valid_ops.addScaled 1 3 false 2
  , valid_ops.addScaled 4 1 false 1
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 1 true 2
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 1 false 1
  , valid_ops.addScaled 2 6 true 2
  , valid_ops.addScaled 2 0 false 4
  , valid_ops.addScaled 4 2 true 0
  , valid_ops.shiftR 4 2
  , valid_ops.shiftL 2 2
  , valid_ops.addScaled 2 4 false 0
  , valid_ops.addScaled 1 5 false 0
  , valid_ops.addScaled 1 5 true 4
  , valid_ops.addScaled 2 1 false 1
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 1 true 2
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 0 true 2
  , valid_ops.addScaled 2 1 false 1
  , valid_ops.addScaled 2 4 true 0
  , valid_ops.shiftR 2 4
  , valid_ops.addScaled 4 6 true 3
  , valid_ops.addScaled 4 6 true 0
  , valid_ops.shiftR 4 2
  , valid_ops.shiftL 6 3
  , valid_ops.addScaled 6 4 false 0
  , valid_ops.addScaled 2 0 true 1
  , valid_ops.addScaled 4 2 false 0
  , valid_ops.addScaled 1 3 true 2
  , valid_ops.addScaled 1 5 false 4
  , valid_ops.addScaled 3 1 true 1
  , valid_ops.shiftL 1 3
  , valid_ops.addScaled 1 3 false 0
  , valid_ops.addScaled 3 5 true 0
  , valid_ops.addScaled 4 3 false 0
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 3 true 1
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 3 false 0
  , valid_ops.shiftL 6 3
  , valid_ops.addScaled 6 4 false 0
  , valid_ops.shiftL 0 6
  , valid_ops.addScaled 0 6 false 0
  , valid_ops.shiftL 6 3
  , valid_ops.addScaled 6 0 false 0
  , valid_ops.shiftL 1 3
  , valid_ops.addScaled 1 3 false 0
  , valid_ops.addScaled 6 1 true 0
  , valid_ops.addScaled 6 1 false 2
  , valid_ops.phaseProduct 6
  , valid_ops.addScaled 6 1 false 1
  , valid_ops.addScaled 6 1 true 3
  , valid_ops.phaseProduct 6
  , valid_ops.addScaled 6 0 true 3
  , valid_ops.addScaled 6 1 true 0
  , valid_ops.addScaled 6 1 false 2
  , valid_ops.addScaled 0 6 true 0
  , valid_ops.shiftR 0 9
  , valid_ops.addScaled 6 2 false 4
  , valid_ops.addScaled 2 0 false 4
  , valid_ops.addScaled 6 2 false 6
  , valid_ops.addScaled 1 5 true 4
  , valid_ops.addScaled 1 5 true 6
  , valid_ops.addScaled 6 1 true 0
  , valid_ops.addScaled 6 1 false 2
  , valid_ops.phaseProduct 6
  , valid_ops.addScaled 6 1 false 0
  , valid_ops.addScaled 6 1 true 2
  , valid_ops.addScaled 4 2 false 3
  , valid_ops.addScaled 6 4 true 3
  , valid_ops.addScaled 6 0 false 9
  , valid_ops.addScaled 6 4 true 0
  , valid_ops.shiftR 6 6
  , valid_ops.addScaled 2 6 false 1
  , valid_ops.addScaled 4 2 true 0
  , valid_ops.addScaled 4 2 false 3
  , valid_ops.addScaled 6 0 false 0
  , valid_ops.shiftL 4 4
  , valid_ops.addScaled 4 0 true 4
  , valid_ops.addScaled 4 6 false 0
  , valid_ops.addScaled 1 3 true 0
  , valid_ops.shiftR 1 3
  , valid_ops.addScaled 3 5 true 0
  , valid_ops.addScaled 1 3 true 0
  , valid_ops.shiftR 1 3
  , valid_ops.addScaled 3 1 true 1
  , valid_ops.addScaled 3 1 false 4
  , valid_ops.addScaled 5 1 false 0
  , valid_ops.addScaled 5 3 false 4
  , valid_ops.addScaled 4 5 false 2
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 5 true 3
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 5 false 2
  , valid_ops.addScaled 2 6 true 0
  , valid_ops.addScaled 4 2 true 8
  , valid_ops.addScaled 4 6 true 0
  , valid_ops.shiftR 4 4
  , valid_ops.addScaled 2 0 true 4
  , valid_ops.addScaled 5 3 true 4
  , valid_ops.addScaled 3 1 true 4
  ]
theorem t0Hpts : t0Pts.length = q t0K := rfl
def t0 : ShorLoweringSetup where
  k := t0K
  hk := by decide
  pts := t0Pts
  hpts := t0Hpts
  good := goodToomCookPoints_of_distinct t0Hpts (by decide +kernel)
  ops := t0Ops
  consumes := by decide +kernel
  returns := by decide +kernel

abbrev t1K : ℕ := 6
def t1Pts : List Point := [Point.int 0, Point.frac 0, Point.int 2, Point.int (-2), Point.frac 2, Point.frac (-2), Point.int 1, Point.int (-1), Point.int 3, Point.frac 3, Point.frac (-3)]
def t1Ops : Prog t1K :=
  [ valid_ops.phaseProduct 0
  , valid_ops.phaseProduct 5
  , valid_ops.addScaled 2 4 false 2
  , valid_ops.addScaled 4 0 true 0
  , valid_ops.addScaled 0 2 false 2
  , valid_ops.addScaled 3 5 false 2
  , valid_ops.addScaled 5 1 true 0
  , valid_ops.addScaled 1 3 false 2
  , valid_ops.addScaled 0 1 false 1
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 true 2
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 false 1
  , valid_ops.addScaled 0 4 true 4
  , valid_ops.addScaled 0 4 false 0
  , valid_ops.addScaled 1 5 true 4
  , valid_ops.addScaled 1 5 false 0
  , valid_ops.addScaled 1 0 false 1
  , valid_ops.phaseProduct 1
  , valid_ops.addScaled 1 0 true 2
  , valid_ops.phaseProduct 1
  , valid_ops.addScaled 1 0 false 1
  , valid_ops.addScaled 0 4 false 4
  , valid_ops.addScaled 0 2 true 2
  , valid_ops.addScaled 2 0 true 1
  , valid_ops.shiftL 0 3
  , valid_ops.addScaled 0 2 false 0
  , valid_ops.addScaled 2 4 true 0
  , valid_ops.addScaled 1 5 false 4
  , valid_ops.addScaled 1 3 true 2
  , valid_ops.addScaled 3 1 true 1
  , valid_ops.shiftL 1 3
  , valid_ops.addScaled 1 3 false 0
  , valid_ops.addScaled 3 5 true 0
  , valid_ops.addScaled 2 3 false 0
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 3 true 1
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 3 false 0
  , valid_ops.shiftL 0 3
  , valid_ops.addScaled 0 2 false 0
  , valid_ops.shiftL 1 3
  , valid_ops.addScaled 1 3 false 0
  , valid_ops.addScaled 0 1 false 1
  , valid_ops.addScaled 0 1 false 0
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 true 1
  , valid_ops.addScaled 0 1 true 0
  , valid_ops.addScaled 0 4 true 6
  , valid_ops.addScaled 0 4 true 4
  , valid_ops.addScaled 1 5 true 6
  , valid_ops.addScaled 1 5 true 4
  , valid_ops.addScaled 1 0 false 1
  , valid_ops.addScaled 1 0 false 0
  , valid_ops.phaseProduct 1
  , valid_ops.addScaled 1 0 true 2
  , valid_ops.addScaled 1 0 true 1
  , valid_ops.phaseProduct 1
  , valid_ops.addScaled 1 0 false 1
  , valid_ops.addScaled 1 0 false 0
  , valid_ops.addScaled 0 2 true 0
  , valid_ops.shiftR 0 3
  , valid_ops.addScaled 2 4 true 0
  , valid_ops.addScaled 0 2 true 0
  , valid_ops.shiftR 0 3
  , valid_ops.addScaled 2 0 true 1
  , valid_ops.addScaled 4 0 false 0
  , valid_ops.addScaled 1 3 true 0
  , valid_ops.shiftR 1 3
  , valid_ops.addScaled 3 5 true 0
  , valid_ops.addScaled 1 3 true 0
  , valid_ops.shiftR 1 3
  , valid_ops.addScaled 3 1 true 1
  , valid_ops.addScaled 5 1 false 0
  ]
theorem t1Hpts : t1Pts.length = q t1K := rfl
def t1 : ShorLoweringSetup where
  k := t1K
  hk := by decide
  pts := t1Pts
  hpts := t1Hpts
  good := goodToomCookPoints_of_distinct t1Hpts (by decide +kernel)
  ops := t1Ops
  consumes := by decide +kernel
  returns := by decide +kernel

abbrev t2K : ℕ := 5
def t2Pts : List Point := [Point.int 0, Point.frac 0, Point.int (-2), Point.int 2, Point.int 1, Point.int (-1), Point.frac 3, Point.frac (-2), Point.frac 2]
def t2Ops : Prog t2K :=
  [ valid_ops.phaseProduct 0
  , valid_ops.phaseProduct 4
  , valid_ops.shiftL 2 2
  , valid_ops.addScaled 2 0 false 0
  , valid_ops.addScaled 1 3 false 2
  , valid_ops.addScaled 2 1 true 1
  , valid_ops.addScaled 2 4 false 4
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 1 false 2
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 0 true 0
  , valid_ops.shiftR 2 1
  , valid_ops.addScaled 1 3 true 2
  , valid_ops.shiftL 0 1
  , valid_ops.addScaled 0 1 false 0
  , valid_ops.addScaled 2 4 true 3
  , valid_ops.addScaled 2 0 false 0
  , valid_ops.shiftR 2 1
  , valid_ops.addScaled 2 3 true 0
  , valid_ops.addScaled 4 2 false 0
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 3 true 1
  , valid_ops.addScaled 4 1 true 1
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 3 true 2
  , valid_ops.addScaled 4 0 false 2
  , valid_ops.addScaled 4 1 true 4
  , valid_ops.addScaled 4 0 false 5
  , valid_ops.addScaled 4 2 false 3
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 2 true 0
  , valid_ops.shiftL 2 1
  , valid_ops.addScaled 2 0 true 0
  , valid_ops.addScaled 4 2 true 1
  , valid_ops.addScaled 4 0 true 5
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 2 3 true 0
  , valid_ops.addScaled 4 1 false 4
  , valid_ops.addScaled 2 1 true 0
  , valid_ops.addScaled 4 3 false 2
  , valid_ops.phaseProduct 4
  , valid_ops.addScaled 4 0 true 3
  , valid_ops.addScaled 4 2 true 1
  , valid_ops.addScaled 0 1 true 0
  , valid_ops.shiftR 0 1
  , valid_ops.addScaled 2 3 true 0
  , valid_ops.shiftR 2 1
  ]
theorem t2Hpts : t2Pts.length = q t2K := rfl
def t2 : ShorLoweringSetup where
  k := t2K
  hk := by decide
  pts := t2Pts
  hpts := t2Hpts
  good := goodToomCookPoints_of_distinct t2Hpts (by decide +kernel)
  ops := t2Ops
  consumes := by decide +kernel
  returns := by decide +kernel

abbrev t3K : ℕ := 4
def t3Pts : List Point := [Point.int 0, Point.frac 0, Point.int (-2), Point.int 2, Point.int 1, Point.frac 2, Point.frac (-2)]
def t3Ops : Prog t3K :=
  [ valid_ops.phaseProduct 0
  , valid_ops.phaseProduct 3
  , valid_ops.addScaled 1 3 false 2
  , valid_ops.addScaled 0 1 true 1
  , valid_ops.addScaled 0 2 false 2
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 false 2
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 true 0
  , valid_ops.addScaled 1 3 true 2
  , valid_ops.addScaled 3 2 false 0
  , valid_ops.addScaled 0 3 true 0
  , valid_ops.addScaled 0 3 true 1
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 3 true 0
  , valid_ops.addScaled 3 0 false 2
  , valid_ops.addScaled 0 1 true 0
  , valid_ops.addScaled 2 0 false 2
  , valid_ops.addScaled 3 2 false 0
  , valid_ops.phaseProduct 3
  , valid_ops.addScaled 3 2 true 2
  , valid_ops.phaseProduct 3
  , valid_ops.addScaled 3 1 true 2
  , valid_ops.addScaled 3 2 false 1
  , valid_ops.addScaled 2 0 true 2
  ]
theorem t3Hpts : t3Pts.length = q t3K := rfl
def t3 : ShorLoweringSetup where
  k := t3K
  hk := by decide
  pts := t3Pts
  hpts := t3Hpts
  good := goodToomCookPoints_of_distinct t3Hpts (by decide +kernel)
  ops := t3Ops
  consumes := by decide +kernel
  returns := by decide +kernel

abbrev t4K : ℕ := 3
def t4Pts : List Point := [Point.int 0, Point.frac 0, Point.int (-1), Point.int 1, Point.frac (-2)]
def t4Ops : Prog t4K :=
  [ valid_ops.phaseProduct 0
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 0 1 true 0
  , valid_ops.addScaled 2 0 false 0
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 1 false 1
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 0 false 0
  , valid_ops.addScaled 2 0 false 1
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 0 1 false 0
  , valid_ops.addScaled 2 0 true 2
  , valid_ops.addScaled 2 1 false 1
  ]
theorem t4Hpts : t4Pts.length = q t4K := rfl
def t4 : ShorLoweringSetup where
  k := t4K
  hk := by decide
  pts := t4Pts
  hpts := t4Hpts
  good := goodToomCookPoints_of_distinct t4Hpts (by decide +kernel)
  ops := t4Ops
  consumes := by decide +kernel
  returns := by decide +kernel

abbrev t5K : ℕ := 3
def t5Pts : List Point := [Point.int 0, Point.frac 0, Point.int (-1), Point.int 1, Point.int (-2)]
def t5Ops : Prog t5K :=
  [ valid_ops.phaseProduct 0
  , valid_ops.phaseProduct 2
  , valid_ops.addScaled 2 1 true 0
  , valid_ops.addScaled 0 2 false 0
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 false 1
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 2 false 0
  , valid_ops.addScaled 0 2 false 1
  , valid_ops.phaseProduct 0
  , valid_ops.addScaled 0 1 false 1
  , valid_ops.addScaled 2 1 false 0
  , valid_ops.addScaled 0 2 true 2
  ]
theorem t5Hpts : t5Pts.length = q t5K := rfl
def t5 : ShorLoweringSetup where
  k := t5K
  hk := by decide
  pts := t5Pts
  hpts := t5Hpts
  good := goodToomCookPoints_of_distinct t5Hpts (by decide +kernel)
  ops := t5Ops
  consumes := by decide +kernel
  returns := by decide +kernel

def policy : ShorPolicySubmission where
  bands := [(2348, t0), (2048, t1), (352, t2), (349, t3), (92, t4), (78, t5)]
  sorted := by decide
  negation := .oneQubit

def submittedDesign : Shor.SubmissionDesign := { readout := .semiclassical }

def submittedAqftDriver : Shor.AqftDriver := { work := .arithmeticCT 46, dataCarry := .arithmeticCT 46, scratch := .arithmeticCT 45 }

end PolicySubmission
