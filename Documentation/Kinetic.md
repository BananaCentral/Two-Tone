# Kinetic

While active, Kinetic stores damage received. When its source-defined duration ends, it releases the source-defined percentage of the stored damage.

The source supplies the duration, release percentage, damage type and target shape. The current combat implementation counts actual HP lost after mitigation and shields, excluding overkill. It ticks at the end of the recipient's turns, excluding the activation turn. Stunned turns count. Reapplying Kinetic replaces the previous activation and clears its stored damage.

The release uses the stored damage as its base, applies the configured damage type's defenses and normal damage vulnerability, and does not critically strike. The release pool is divided among the selected targets in formation order. A defeated recipient does not release Kinetic.

No existing character or rune has been assigned Kinetic yet.
