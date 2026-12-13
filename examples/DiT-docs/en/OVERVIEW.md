# How Diffusion Transformers generate images

Given an ImageNet class, a diffusion model starts with noise and gradually produces an image of that class. In [*Scalable Diffusion Models with Transformers*](https://arxiv.org/abs/2212.09748), William Peebles and Saining Xie replaced the U-Net that denoises a latent image with a Transformer. They studied two ways to spend more computation on each denoising step. How does image quality change if the Transformer gets deeper and wider? What happens if the same network processes more patches per image?

The [project page](https://www.wpeebles.com/DiT) shows what different models generate from the same noise and class label. The [PyTorch release](https://github.com/facebookresearch/DiT/tree/ed81ce2229091fd4ecc9a223645f95cf379d582b) includes training and sampling code, with pretrained weights available for two image resolutions.

## How many tokens does one image need?

A pretrained variational autoencoder (VAE) compresses a 256×256 RGB image into a 32×32 grid of four-channel latent vectors. The diffusion process adds and removes noise on this smaller grid. During generation, the VAE decodes the final grid just once.

DiT divides the noisy grid into nonoverlapping square patches, projects each patch into a token and adds a two-dimensional position encoding. The number after the slash in a model name gives the side length of a patch in latent space.

| Model | Latent sites per patch | Patch grid | Tokens per image |
| --- | --- | --- | --- |
| DiT-XL/8 | 8×8 | 4×4 | 16 |
| DiT-XL/4 | 4×4 | 8×8 | 64 |
| DiT-XL/2 | 2×2 | 16×16 | 256 |

All three Transformers have the same depth and width. Halving the patch width quadruples the token count and gives self-attention sixteen times as many token pairs to consider. Models with similar parameter counts can therefore differ substantially in the cost of one denoising step. The paper measures that cost in billions of floating-point operations (GFLOPs) per forward pass.

## How the class label guides denoising

For each image, the training loop picks a random timestep. It adds the corresponding amount of Gaussian noise to the latent and keeps that noise as a target. The timestep tells DiT how noisy the input is. The class label tells it what to draw.

DiT adds the timestep and class embeddings and sends the sum to every Transformer block. A conditioning mechanism called **adaLN-Zero** uses that vector to shift and scale normalized features and to gate the residual updates from attention and the feedforward network. The gates start at zero, so each block initially passes its input through unchanged. As training proceeds, the model learns how much to update each feature for a given class and noise level. Self-attention lets the patches exchange information.

DiT reassembles its output tokens into a grid. One group of channels predicts the noise added during training. A second group learns variance parameters through a variational objective. Together these outputs specify the distribution from which the sampler draws the next latent.

Training occasionally hides the class label so the same model also learns to denoise without a class. At sampling time, classifier-free guidance (CFG) uses the difference between predictions with and without the label to steer the image toward the requested class. After the last denoising step, the VAE converts the latent to an RGB image.

## How the paper tests scaling

The authors evaluated image quality with Fréchet Inception Distance (FID). They generated 50,000 images with 250 DDPM steps per image and used the [ADM evaluation suite](https://github.com/openai/guided-diffusion/blob/main/evaluations/README.md) to compute FID-50K. FID compares the means and covariances of Inception features from generated and reference images. Lower values indicate closer agreement. For a fair comparison, hold the reference set, resolution, VAE decoder, sampling steps and guidance settings fixed.

On DiT-XL/2, the authors compared four ways of conditioning the model, using extra input tokens, cross-attention, adaptive layer normalization or adaLN-Zero. The lowest FID came from adaLN-Zero, which they then used across four model sizes (S, B, L and XL) and three patch sizes. The PyTorch release implements those 12 combinations.

[Figures 6 through 9 of the paper](https://openaccess.thecvf.com/content/ICCV2023/papers/Peebles_Scalable_Diffusion_Models_with_Transformers_ICCV_2023_paper.pdf#page=6) answer two different questions.

1. **At the same training step, which models produce better samples?** Read Figure 6 first at a fixed patch size, then at a fixed model size. The authors report lower FID on ImageNet both as networks grew and as patches got smaller. Their scaling experiments used no CFG unless stated otherwise.
2. **What quality does a fixed training budget buy?** Larger models cost more per update, so equal step counts can mean different training costs. Pick a total training cost on the horizontal axis of Figure 9 and compare the FID values where the curves cross that budget.

The authors ran the original experiments in JAX and ported the weights to PyTorch. Their [notes on numerical precision](https://github.com/facebookresearch/DiT/blob/ed81ce2229091fd4ecc9a223645f95cf379d582b/README.md#differences-from-jax) explain why samples from the port can differ.

## Further reading

- [Data flow](DATA_FLOW.md) traces an image through the model and maps an archive index back to the PNG and the process that wrote it.
- [Code structure](CODE_STRUCTURE.md) identifies the interfaces to check when changing the architecture, conditioning or diffusion objective.
- [User guide](USER.md) covers the first sample grid, training, distributed sampling, every command-line option and checks for completed outputs.
